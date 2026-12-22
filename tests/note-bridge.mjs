// Exercise the actual Mac bridge against a synthetic desktop. Never invoke
// osascript, read the user's clipboard or open a real Codex chat.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const source = execFileSync(process.env.PYTHON || 'python3', [
  '-B', '-c', 'from scripts.note_chat import _OPEN_THREAD; print(_OPEN_THREAD)',
], { cwd: new URL('../', import.meta.url), encoding: 'utf8' });

const thread = '11111111-2222-3333-4444-555555555555';
const expected = 'codex://threads/' + thread;
const text = '测试笔记 🐣\n序号 2 & prompt=3';

function simulate({
  url = 'app://-/index.html', app = 'com.openai.codex', focused = true, dom = 'ProseMirror',
  typed = '', trusted = true, link = expected, afterLink = '', swap = false, drop = false,
  want = 'copied', shortcut = false, fill = false,
}) {
  const field = {
    AXValue: typed, AXRole: 'AXTextArea', AXFocused: focused, AXDOMClassList: [dom],
    AXParent: { AXRole: 'AXWebArea', AXURL: { absoluteString: url } },
  };
  const target = { AXFocusedUIElement: field };
  const opens = [], writes = [], keys = [];
  let version = 22, clip = expected; // Even a matching old clipboard value proves nothing.
  const workspace = {
    frontmostApplication: { bundleIdentifier: app, processIdentifier: 281 },
    URLForApplicationToOpenURL: () => true,
    openURL(value) { opens.push(value); return true; },
  };
  const board = {
    get changeCount() { return version; },
    get clearContents() { clip = ''; version++; return true; },
    stringForType() { return clip; },
    setStringForType(value) { clip = value; version++; return true; },
  };
  const $ = Object.assign(x => x, {
    NSWorkspace: { sharedWorkspace: workspace },
    NSFileHandle: { fileHandleWithStandardInput: { readDataToEndOfFile: JSON.stringify({ text, thread }) } },
    NSString: { alloc: { initWithDataEncoding: x => x } }, NSURL: { URLWithString: x => x },
    NSBundle: { bundleWithURL: () => ({ bundleIdentifier: 'com.openai.codex' }) },
    NSPasteboard: { generalPasteboard: board },
    AXIsProcessTrusted: () => trusted, AXUIElementCreateApplication: () => target,
    AXUIElementSetMessagingTimeout() {},
    AXUIElementCopyAttributeValue(e, k, ref) {
      if (!e || !(k in e)) return -1;
      ref[0] = e[k];
      return 0;
    },
    CFEqual: (a, b) => a === b,
    AXUIElementSetAttributeValue(e, k, v) {
      writes.push([k, v]);
      if (!drop) e.AXValue = v;
      return 0;
    },
    kCGEventFlagMaskCommand: 1048576, kCGEventFlagMaskAlternate: 524288,
    CGEventCreateKeyboardEvent: (_, k, down) => ({ k, down }),
    CGEventSetFlags: (e, f) => { e.f = f; },
    CGEventPostToPid(pid, e) {
      keys.push({ pid, ...e });
      if (!e.down || !link) return;
      clip = link;
      version++;
      field.AXValue = afterLink;
      if (swap) target.AXFocusedUIElement = { ...field };
    },
  });
  const ObjC = { import() {}, bindFunction() {}, unwrap: x => x, deepUnwrap: x => x };
  const got = runInNewContext(source, { ObjC, $, Ref: () => [], delay() {} }, { timeout: 500 });
  assert.equal(got, want);
  assert.deepEqual(opens, [expected]);
  assert.deepEqual(keys, shortcut ? [true, false].map(down => ({ pid: 281, k: 37, down, f: 1572864 })) : []);
  assert.deepEqual(writes, fill ? [['AXSelectedText', text]] : []);
  if (want === 'copy_required') assert.equal(clip, link);
  else if (shortcut || !fill) assert.equal(clip, text);
}

test('Mac note handoff requires a verified, focused, empty Codex composer', () => {
  for (const data of [
    { trusted: false }, { focused: false }, { app: 'other' }, { dom: 'another' },
    { typed: '未发送的草稿' }, { url: 'https://example.org/threads/' + thread },
    { url: 'app://-/local/0123' }, { url: 'app://-/local/' + thread, fill: true, want: 'filled' },
  ]) simulate(data);
});

test('A fresh chat link must match before insertion, even if the previous clipboard matched', () => {
  for (const data of [
    { fill: true, want: 'filled' }, { link: 'codex://threads/ffff-1111' }, { link: null },
    { afterLink: '新的输入' }, { swap: true }, { link: 'intervening copy', want: 'copy_required' },
    { fill: true, drop: true, want: 'check' },
  ]) simulate({ ...data, shortcut: true });
});
