// Official Puter SDK adapter. Stdout is exclusively bounded, credential-free JSONL.
"use strict";
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const readline = require("node:readline");

function errorCode(error) {
    const code = String(error?.code || error?.error?.code || "").toLowerCase();
    if (["insufficient_funds", "insufficient_credits", "usage_limit_reached"].includes(code)) return "credits";
    if (["too_many_requests", "rate_limit_exceeded", "rate_limit"].includes(code)) return "quota";
    if (["auth_required", "auth_failed", "unauthorized", "invalid_token", "token_expired"].includes(code)) return "auth";
    if (["network_error", "request_timeout", "upstream_timeout"].includes(code)) return "network";
    if (["model_not_found", "invalid_model"].includes(code)) return "model";
    if (["AbortError", "TimeoutError"].includes(error?.name)) return "cancelled";
    return "provider";
}

function credentialPath(root) { return path.join(root, "auth.json"); }

function saveCredential(root, token) {
    if (typeof token !== "string" || !token || token.length > 16384) throw {code: "auth_failed"};
    fs.mkdirSync(root, {recursive: true, mode: 0o700});
    const directory = fs.lstatSync(root);
    if (!directory.isDirectory() || directory.isSymbolicLink()) throw {code: "auth_failed"};
    fs.chmodSync(root, 0o700);
    const temporary = path.join(root, `.auth-${crypto.randomBytes(12).toString("hex")}.tmp`);
    let fd;
    try {
        fd = fs.openSync(temporary, fs.constants.O_CREAT | fs.constants.O_EXCL | fs.constants.O_WRONLY, 0o600);
        fs.writeFileSync(fd, JSON.stringify({token}));
        fs.fsyncSync(fd);
        fs.closeSync(fd);
        fd = undefined;
        fs.renameSync(temporary, credentialPath(root));
    } finally {
        if (fd !== undefined) fs.closeSync(fd);
        if (fs.existsSync(temporary)) fs.unlinkSync(temporary);
    }
}

function readCredential(root) {
    let fd;
    try {
        fd = fs.openSync(credentialPath(root), fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
        const info = fs.fstatSync(fd);
        if (!info.isFile() || info.size > 32768 || (info.mode & 0o077) ||
            (process.getuid && info.uid !== process.getuid())) throw {code: "auth_failed"};
        const token = JSON.parse(fs.readFileSync(fd, "utf8")).token;
        if (typeof token !== "string" || !token || token.length > 16384) throw {code: "auth_failed"};
        return token;
    } catch {
        throw {code: "auth_required"};
    } finally {
        if (fd !== undefined) fs.closeSync(fd);
    }
}

async function runOperation({operation, request, root, sdk, emit, signal}) {
    if (operation === "login") {
        emit({type: "status", text: "Complete Puter sign-in in your browser."});
        saveCredential(root, await sdk.getAuthToken());
        emit({type: "done"});
        return;
    }
    const puter = sdk.init(readCredential(root));
    if (operation === "models") {
        const models = await puter.ai.listModels();
        if (!Array.isArray(models)) throw {code: "invalid_response"};
        let count = 0;
        for (const entry of models) {
            const id = entry?.puterId || entry?.id;
            if (typeof id !== "string" || !id || id.length > 256 || /[\x00-\x1f\x7f-\x9f]/.test(id)) continue;
            emit({type: "model", id, free: id.endsWith(":free")});
            if (++count >= 1000) break;
        }
        emit({type: "done"});
        return;
    }
    if (operation !== "chat" || typeof request.model !== "string" || !request.model ||
        request.model.length > 256 || !Array.isArray(request.messages) ||
        request.messages.length > 20 ||
        request.messages.some(message =>
            !["system", "user", "assistant"].includes(message.role) || typeof message.content !== "string")) {
        throw {code: "invalid_request"};
    }
    const response = await puter.ai.chat(request.messages, {
        model: request.model, stream: true, max_tokens: 512, fallback: false,
        tools: [], toolChoice: "none", signal,
    });
    if (!response || typeof response[Symbol.asyncIterator] !== "function") throw {code: "invalid_response"};
    let length = 0;
    for await (const chunk of response) {
        if (chunk?.type === "error") throw chunk;
        if (["tool_use", "tool_use_start", "tool_call", "function_call"].includes(chunk?.type)) throw {code: "tool_call"};
        if (typeof chunk?.text === "string" && chunk.text) {
            length += chunk.text.length;
            if (length > 16000) throw {code: "output_limit"};
            emit({type: "delta", text: chunk.text});
        }
    }
    if (!length) throw {code: "empty_response"};
    emit({type: "done"});
}

async function main() {
    // Avoid printing raw SDK errors, authentication callbacks, tokens or prompts.
    for (const method of ["log", "warn", "error", "debug", "info"]) console[method] = () => {};
    const emit = record => process.stdout.write(JSON.stringify(record) + "\n");
    const controller = new AbortController();
    for (const name of ["SIGTERM", "SIGINT"]) {
        process.on(name, () => {
            controller.abort();
            setTimeout(() => process.exit(130), 200).unref();
        });
    }
    try {
        const root = process.env.AMBERWRITE_PUTER_DIR;
        if (!root || !path.isAbsolute(root)) throw {code: "invalid_request"};
        const runtime = JSON.parse(fs.readFileSync(path.join(root, "runtime.json"), "utf8"));
        const sdk = require(runtime.sdk);
        const lines = readline.createInterface({input: process.stdin, crlfDelay: Infinity});
        let input = "";
        for await (const line of lines) {
            input += line;
            if (input.length > 65536) throw {code: "invalid_request"};
        }
        await runOperation({
            operation: process.argv[2], request: JSON.parse(input || "{}"),
            root, sdk, emit, signal: controller.signal,
        });
    } catch (error) {
        emit({type: "error", code: errorCode(error)});
        process.exitCode = 1;
    }
}

module.exports = {runOperation, saveCredential, readCredential, errorCode};
if (require.main === module) {
    process.stdout.on("error", () => process.exit(1));
    main().then(() => {
        process.stdout.write("", () => process.exit(process.exitCode || 0));
    });
}
