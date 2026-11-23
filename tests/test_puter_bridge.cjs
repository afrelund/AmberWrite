"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {runOperation, readCredential, saveCredential, errorCode} = require("../amberbook/puter_bridge.cjs");

function fixture(t) {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "amberwrite-puter-test-"));
    t.after(() => fs.rmSync(root, {recursive: true, force: true}));
    return root;
}

test("login stores a private credential without emitting it", async t => {
    const root = fixture(t), events = [];
    const dummy = "dummy-session-not-a-real-credential";
    let logins = 0;
    await runOperation({
        operation: "login", root, request: {},
        sdk: {getAuthToken: async () => {logins++; return dummy;}},
        emit: event => events.push(event),
    });
    assert.equal(logins, 1);
    assert.equal(fs.statSync(path.join(root, "auth.json")).mode & 0o777, 0o600);
    assert.equal(fs.statSync(root).mode & 0o777, 0o700);
    assert.equal(JSON.stringify(events).includes(dummy), false);
    assert.equal(readCredential(root), dummy);
});

test("no credential means no init, model request or spontaneous login", async t => {
    const root = fixture(t);
    await assert.rejects(runOperation({
        operation: "models", root, request: {}, emit: () => {},
        sdk: {init: () => {throw Error("must not run");},
              getAuthToken: () => {throw Error("must not sign in");}},
    }), error => error.code === "auth_required");
});

test("models and streamed replies use selected model, bounded output and no fallback", async t => {
    const root = fixture(t), events = [], calls = [];
    saveCredential(root, "dummy-session-not-a-real-credential");
    const sdk = {init: () => ({ai: {
        listModels: async () => [{id: "raw", puterId: "provider/model:free"}],
        chat: async (messages, options) => {
            calls.push({messages, options});
            return (async function* () {yield {text: "Golden "}; yield {text: "prose."};})();
        },
    }})};
    await runOperation({operation: "models", root, request: {}, sdk, emit: e => events.push(e)});
    assert.deepEqual(events[0], {type: "model", id: "provider/model:free", free: true});
    events.length = 0;
    const messages = [{role: "user", content: "Help me write"}];
    await runOperation({operation: "chat", root, request: {model: "chosen-model", messages},
                        sdk, emit: e => events.push(e)});
    assert.equal(calls[0].options.model, "chosen-model");
    assert.equal(calls[0].options.fallback, false);
    assert.equal(calls[0].options.max_tokens, 512);
    assert.equal(calls[0].options.toolChoice, "none");
    assert.deepEqual(calls[0].options.tools, []);
    assert.deepEqual(events, [{type:"delta", text:"Golden "}, {type:"delta", text:"prose."}, {type:"done"}]);
});

test("stream errors, tools and limits never emit successful completion", async t => {
    const root = fixture(t);
    saveCredential(root, "dummy-session-not-a-real-credential");
    for (const chunk of [{type:"error",code:"insufficient_funds",message:"do not expose"},
                         {type:"tool_use"}, {text:"X".repeat(16001)}]) {
        const events = [];
        const sdk = {init: () => ({ai: {chat: async () => (async function* () {yield chunk;})()}})};
        await assert.rejects(runOperation({
            operation:"chat", root, request:{model:"selected", messages:[]},
            sdk, emit:e => events.push(e),
        }));
        assert.equal(events.some(e => e.type === "done"), false);
    }
    assert.equal(errorCode({code:"insufficient_funds",message:"private detail"}), "credits");
});

test("unsafe credential permissions and symlinks are refused", t => {
    const root = fixture(t);
    saveCredential(root, "dummy-session-not-a-real-credential");
    fs.chmodSync(path.join(root, "auth.json"), 0o644);
    assert.throws(() => readCredential(root));
    fs.unlinkSync(path.join(root, "auth.json"));
    fs.writeFileSync(path.join(root, "elsewhere"), '{"token":"dummy"}', {mode:0o600});
    fs.symlinkSync(path.join(root, "elsewhere"), path.join(root, "auth.json"));
    assert.throws(() => readCredential(root));
});
