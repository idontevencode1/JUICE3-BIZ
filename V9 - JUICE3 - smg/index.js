/**
 * NERV Headlines — SillyTavern Server Plugin
 *
 * Watches for a trigger word in outgoing messages.
 * When found, fetches the live headline digest from your Flask cache
 * and injects it into the system prompt for that generation only.
 *
 * Trigger word (case-insensitive): Analyz3
 *
 * Setup:
 *   1. Drop the nerv-headlines/ folder into SillyTavern/plugins/
 *   2. In config.yaml set:  enableServerPlugins: true
 *   3. Restart SillyTavern
 *   4. In chat, type "Analyz3" anywhere in your message to trigger injection
 *
 * Endpoints added to ST:
 *   GET  /api/plugins/nerv-headlines/status   — is Flask reachable?
 *   GET  /api/plugins/nerv-headlines/digest   — preview the current digest
 *   POST /api/plugins/nerv-headlines/trigger  — set trigger word at runtime
 *   POST /api/plugins/nerv-headlines/analyze  — SSE stream: runs Analyz3 via OpenRouter
 */

'use strict';

const FLASK_CACHE_URL  = 'http://localhost:5000/api/cache/all';
const MAX_PER_COUNTRY  = 20;              // cap headlines per country
const DIGEST_TTL_MS    = 2 * 60 * 1000;  // cache digest for 2 min

// ── OpenRouter config ────────────────────────────────────────────────────────
// Read from ST's config or fall back to env variable.
// You can also hard-code your key here during testing:
//   const OPENROUTER_API_KEY = 'sk-or-v1-...';
const OPENROUTER_API_KEY = process.env.OPENROUTER_API_KEY || '';
const OPENROUTER_MODEL   = process.env.OPENROUTER_MODEL   || 'anthropic/claude-sonnet-4-5';
const OPENROUTER_URL     = 'https://openrouter.ai/api/v1/chat/completions';

// ── State ────────────────────────────────────────────────────────────────────

let triggerWord    = 'Analyz3';
let _lastDigest    = null;
let _lastFetchedAt = 0;
let _pendingInject = false;


// ── Digest fetch & format ────────────────────────────────────────────────────

async function fetchDigest() {
    const now = Date.now();
    if (_lastDigest && (now - _lastFetchedAt) < DIGEST_TTL_MS) {
        console.log('[NERV] Returning cached digest');
        return _lastDigest;
    }

    console.log('[NERV] Fetching fresh digest from Flask…');
    const res = await fetch(FLASK_CACHE_URL, { signal: AbortSignal.timeout(10000) });
    if (!res.ok) throw new Error(`Flask responded ${res.status}`);

    const data = await res.json();
    const countries = Object.keys(data).sort();

    const lines = [
        '// NERV GLOBAL INTELLIGENCE DIGEST',
        `// ${countries.length} TERRITORIES REPORTING | ${new Date().toUTCString()}`,
        '// The following is a live feed of world headlines. Read them before responding.',
        '',
    ];

    for (const country of countries) {
        const headlines = (data[country].headlines || []).slice(0, MAX_PER_COUNTRY);
        if (!headlines.length) continue;

        lines.push(`=== ${country.toUpperCase()} ===`);
        for (const h of headlines) {
            let line = `• ${h.title}`;
            if (h.source)                      line += `  [${h.source}]`;
            if (h.topics && h.topics.length)   line += `  (${h.topics.join(', ')})`;
            lines.push(line);
        }
        lines.push('');
    }

    _lastDigest    = lines.join('\n');
    _lastFetchedAt = now;
    console.log(`[NERV] Digest built — ${countries.length} countries, ${_lastDigest.length} chars`);
    return _lastDigest;
}


// ── Trigger detection (existing ST chat intercept) ───────────────────────────

async function onGenerate(data) {
    try {
        const messages = data.chat || [];

        const lastUser = [...messages].reverse().find(m => m.role === 'user' || m.is_user);
        const userText = lastUser?.content || lastUser?.mes || '';

        const triggered = userText.toLowerCase().includes(triggerWord.toLowerCase());

        if (!triggered && !_pendingInject) {
            return;
        }

        if (triggered) {
            console.log(`[NERV] Trigger word detected — injecting digest`);
            _pendingInject = false;
        }

        const digest = await fetchDigest();
        const injection = `\n\n${'─'.repeat(60)}\n${digest}\n${'─'.repeat(60)}\n`;

        let injected = false;
        for (const msg of messages) {
            if (msg.role === 'system') {
                msg.content += injection;
                injected = true;
                break;
            }
        }
        if (!injected) {
            messages.unshift({ role: 'system', content: injection });
        }

        console.log('[NERV] Digest injected into prompt');

    } catch (err) {
        console.error('[NERV] Injection error:', err.message);
    }
}


// ── /analyze SSE endpoint ────────────────────────────────────────────────────
// Called by globe.html when the operator clicks "INITIATE ANALYSIS".
// Streams OpenRouter response tokens back as SSE.

async function handleAnalyze(req, res) {
    // ── Resolve API key ──
    // Priority: request body → env var → ST config globals
    let apiKey = req.body?.apiKey || OPENROUTER_API_KEY;

    // Try reading from ST's in-memory config if available
    if (!apiKey) {
        try {
            const config = global.serverConfig || require('./config.json');
            apiKey = config.openRouterApiKey || config.apiKey || '';
        } catch { /* ignore */ }
    }

    if (!apiKey) {
        res.status(503).json({ error: 'No OpenRouter API key configured. Set OPENROUTER_API_KEY env var or pass apiKey in request body.' });
        return;
    }

    const model = req.body?.model || OPENROUTER_MODEL;

    // ── Set up SSE ──
    res.setHeader('Content-Type', 'text/event-stream');
    res.setHeader('Cache-Control', 'no-cache');
    res.setHeader('Connection', 'keep-alive');
    res.setHeader('Access-Control-Allow-Origin', '*');
    res.flushHeaders();

    const send = (event, data) => {
        res.write(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`);
    };

    try {
        // ── Fetch digest ──
        send('status', { msg: 'FETCHING GLOBAL INTELLIGENCE DIGEST…' });
        const digest = await fetchDigest();
        send('status', { msg: `DIGEST LOADED — ${digest.length} chars — INITIATING ANALYSIS…` });

        // ── Build messages ──
        const messages = [
            {
                role: 'system',
                content: `You are CASPER-3, a NERV MAGI analyst system. You have access to a live global intelligence digest. Provide incisive geopolitical analysis. Be direct, analytical, and precise. Format your response for a terminal display — no markdown headers, no bullet points. Use plain prose in short focused paragraphs separated by blank lines. Lead with the most significant global pattern or risk you identify.`
            },
            {
                role: 'system',
                content: `\n${'─'.repeat(60)}\n${digest}\n${'─'.repeat(60)}\n`
            },
            {
                role: 'user',
                content: 'Analyz3'
            }
        ];

        // ── Stream from OpenRouter ──
        const orRes = await fetch(OPENROUTER_URL, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${apiKey}`,
                'Content-Type': 'application/json',
                'HTTP-Referer': 'http://localhost',
                'X-Title': 'NERV MAGI Globe',
            },
            body: JSON.stringify({
                model,
                messages,
                stream: true,
                max_tokens: 1024,
            }),
            signal: AbortSignal.timeout(120000),
        });

        if (!orRes.ok) {
            const errText = await orRes.text();
            send('error', { msg: `OpenRouter error ${orRes.status}: ${errText}` });
            res.end();
            return;
        }

        // ── Parse SSE stream from OpenRouter ──
        const reader  = orRes.body;
        let   buffer  = '';

        for await (const chunk of reader) {
            buffer += Buffer.isBuffer(chunk) ? chunk.toString('utf8') : chunk;

            // Split on SSE boundaries
            const lines = buffer.split('\n');
            buffer = lines.pop(); // keep incomplete last line

            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                const raw = line.slice(6).trim();
                if (raw === '[DONE]') {
                    send('done', { msg: 'ANALYSIS COMPLETE' });
                    res.end();
                    return;
                }
                try {
                    const json  = JSON.parse(raw);
                    const delta = json.choices?.[0]?.delta?.content;
                    if (delta) {
                        send('token', { text: delta });
                    }
                } catch { /* skip malformed */ }
            }
        }

        send('done', { msg: 'ANALYSIS COMPLETE' });
        res.end();

    } catch (err) {
        console.error('[NERV] /analyze error:', err.message);
        send('error', { msg: `SYSTEM ERROR: ${err.message}` });
        res.end();
    }
}


// ── Plugin init ──────────────────────────────────────────────────────────────

async function init(router) {
    console.log(`[NERV] Headlines plugin loaded — trigger word: "${triggerWord}"`);

    // Status endpoint
    router.get('/status', async (req, res) => {
        try {
            const r = await fetch(FLASK_CACHE_URL, { signal: AbortSignal.timeout(4000) });
            const data = await r.json();
            const count = Object.keys(data).length;
            res.json({
                plugin:  'nerv-headlines',
                status:  'ok',
                trigger: triggerWord,
                flask:   'reachable',
                cached_countries: count,
                digest_age_s: _lastFetchedAt ? Math.floor((Date.now() - _lastFetchedAt) / 1000) : null,
                analyze_key_configured: !!OPENROUTER_API_KEY,
            });
        } catch (err) {
            res.status(503).json({
                plugin: 'nerv-headlines',
                status: 'degraded',
                flask:  'unreachable',
                error:  err.message,
            });
        }
    });

    // Digest preview
    router.get('/digest', async (req, res) => {
        try {
            const digest = await fetchDigest();
            res.type('text/plain').send(digest);
        } catch (err) {
            res.status(500).json({ error: err.message });
        }
    });

    // Change trigger word at runtime
    router.post('/trigger', (req, res) => {
        const { word } = req.body || {};
        if (!word || typeof word !== 'string') {
            return res.status(400).json({ error: 'Provide { "word": "yourTrigger" }' });
        }
        triggerWord = word.trim();
        console.log(`[NERV] Trigger word updated to: "${triggerWord}"`);
        res.json({ trigger: triggerWord });
    });

    // ★ NEW: Streaming analysis endpoint
    router.post('/analyze', handleAnalyze);

    // CORS preflight for /analyze (globe.html is on a different port)
    router.options('/analyze', (req, res) => {
        res.setHeader('Access-Control-Allow-Origin', '*');
        res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS');
        res.setHeader('Access-Control-Allow-Headers', 'Content-Type');
        res.sendStatus(204);
    });

    return Promise.resolve();
}

async function exit() {
    console.log('[NERV] Headlines plugin unloaded');
    return Promise.resolve();
}

module.exports = {
    init,
    exit,
    onGenerate,
    info: {
        id:          'nerv-headlines',
        name:        'NERV Global Intelligence Headlines',
        description: `Injects live world headlines into the system prompt when the trigger word "${triggerWord}" appears in the user message. Also exposes a /analyze SSE endpoint for the MAGI globe panel.`,
    },
};
