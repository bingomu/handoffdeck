"""Prepare a local Codex composer without sending a message or starting a task."""
import json
import re
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from urllib.parse import quote, urlencode

from board import Problem, UUID_PATTERN, check_version
from scripts.note_threads import list_threads


# The URL may contain private notes. Keep it off the command line, and only
# hand it to the Codex desktop client registered for the scheme on this Mac.
_OPEN_CODEX = """
ObjC.import('AppKit')
const data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile
const value = $.NSString.alloc.initWithDataEncoding(data, $.NSUTF8StringEncoding)
const url = $.NSURL.URLWithString(value)
const workspace = $.NSWorkspace.sharedWorkspace
const app = workspace.URLForApplicationToOpenURL(url)
if (!app || ObjC.unwrap($.NSBundle.bundleWithURL(app).bundleIdentifier) !== 'com.openai.codex')
    throw Error('Codex unavailable')
if (!workspace.openURL(url)) throw Error('Could not open Codex')
"""


# Existing threads only have an open link. If macOS exposes enough information,
# address the verified composer directly. The only shortcut is Copy Chat Deep
# Link in Codex. Never simulate typing/pasting, submit, focus or ask for access.
_COMPOSER = r"""
function attribute(element, key) {
    const ref = Ref()
    if (!element || $.AXUIElementCopyAttributeValue(element, $(key), ref) !== 0) return null
    return ref[0]
}
function composer() {
    const front = workspace.frontmostApplication
    if (ObjC.unwrap(front.bundleIdentifier) !== 'com.openai.codex') return null
    const app = $.AXUIElementCreateApplication(front.processIdentifier)
    $.AXUIElementSetMessagingTimeout(app, 0.2)
    const field = attribute(app, 'AXFocusedUIElement')
    if (!field || ObjC.unwrap(attribute(field, 'AXRole')) !== 'AXTextArea' ||
        !ObjC.unwrap(attribute(field, 'AXFocused'))) return null
    const classes = ObjC.deepUnwrap(attribute(field, 'AXDOMClassList'))
    if (!Array.isArray(classes) || !classes.includes('ProseMirror')) return null
    let node = field
    for (let depth = 0; node && depth < 40; depth++) {
        node = attribute(node, 'AXParent')
        if (!node || ObjC.unwrap(attribute(node, 'AXRole')) !== 'AXWebArea') continue
        const location = attribute(node, 'AXURL')
        if (!location) return null
        const address = ObjC.unwrap(location.absoluteString)
        // An embedded page, a search result or a title match is insufficient.
        const match = /^app:\/\/-\/(?:local|threads)\/([a-f0-9-]+)\/?(?:[?#].*)?$/.exec(address)
        if (!match && address !== 'app://-/index.html') return null
        return {field, pid: front.processIdentifier, route: match ? match[1] : null}
    }
    return null
}
function stillEmpty(target) {
    const current = composer()
    return current && current.pid === target.pid && current.route === target.route &&
        $.CFEqual(target.field, current.field) && ObjC.unwrap(attribute(current.field, 'AXValue')) === ''
}
function verifyLink(target, id, copy) {
    if (target.route) return target.route === id
    // On the generic Electron document, ask only the verified Codex process
    // for its active chat link (Cmd+Option+L). A preexisting link never counts.
    const flags = Number($.kCGEventFlagMaskCommand) | Number($.kCGEventFlagMaskAlternate)
    const down = $.CGEventCreateKeyboardEvent(null, 37, true)
    const up = $.CGEventCreateKeyboardEvent(null, 37, false)
    $.CGEventSetFlags(down, flags)
    $.CGEventSetFlags(up, flags)
    if (!stillEmpty(target) || copy.board.changeCount !== copy.version) return false
    $.CGEventPostToPid(target.pid, down)
    $.CGEventPostToPid(target.pid, up)
    for (let tick = 0; tick < 12; tick++) {
        delay(0.05)
        const changed = copy.board.changeCount
        if (changed === copy.version) continue
        const link = ObjC.unwrap(copy.board.stringForType($.NSPasteboardTypeString))
        if (!/^codex:\/\/threads\/[a-f0-9-]+$/.test(link) || changed !== copy.board.changeCount) return false
        copy.version = changed
        copy.used = true
        return link === 'codex://threads/' + id
    }
    return false
}
function tryFill(id, text, copy) {
    ObjC.import('ApplicationServices')
    if (!$.AXIsProcessTrusted()) return 'manual'
    // Bridge both AXUIElementRef and generic CFTypeRef results as objects.
    // Otherwise JXA rejects AXParent/AXRole access on the returned field.
    ObjC.bindFunction('AXUIElementCopyAttributeValue', ['int',['id','id','id*']])
    ObjC.bindFunction('AXUIElementCreateApplication', ['id',['int']])
    ObjC.bindFunction('AXUIElementSetMessagingTimeout', ['int',['id','float']])
    ObjC.bindFunction('AXUIElementSetAttributeValue', ['int',['id','id','id']])
    for (let step = 0; step < 12; step++) {
        delay(0.12)
        const target = composer()
        if (!target) continue
        const field = target.field
        if (ObjC.unwrap(attribute(field, 'AXValue')) !== '') return 'manual'
        delay(0.32)
        if (!verifyLink(target, id, copy) || !stillEmpty(target)) return 'manual'
        if ($.AXUIElementSetAttributeValue(field, $('AXSelectedText'), $(text)) !== 0) return 'manual'
        delay(0.08)
        return ObjC.unwrap(attribute(field, 'AXValue')) === text ? 'filled' : 'check'
    }
    return 'manual'
}
"""

_OPEN_THREAD = _COMPOSER + """
ObjC.import('AppKit')
const workspace = $.NSWorkspace.sharedWorkspace
function openThread() {
    const data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile
    const req = JSON.parse(ObjC.unwrap($.NSString.alloc.initWithDataEncoding(data, $.NSUTF8StringEncoding)))
    const url = $.NSURL.URLWithString($('codex://threads/' + req.thread))
    const app = workspace.URLForApplicationToOpenURL(url)
    if (!app || ObjC.unwrap($.NSBundle.bundleWithURL(app).bundleIdentifier) !== 'com.openai.codex')
        throw Error('Codex unavailable')
    const clipboard = $.NSPasteboard.generalPasteboard
    const copy = {board: clipboard, version: clipboard.changeCount, used: false}
    if (!workspace.openURL(url)) throw Error('Could not open Codex')
    let result
    try { result = tryFill(req.thread, req.text, copy) } catch (_) { result = 'manual' }
    if (result !== 'manual' && !copy.used) return result
    let fallback = 'copy_required'
    if (clipboard.changeCount === copy.version) {
        clipboard.clearContents
        if (clipboard.setStringForType($(req.text), $.NSPasteboardTypeString)) fallback = 'copied'
    }
    return result === 'manual' ? fallback : result
}
openThread()
"""


def _existing(board, thread, text):
    if not isinstance(thread, str) or not re.fullmatch(UUID_PATTERN, thread, re.ASCII):
        raise Problem("请从当前项目中选择对话。", code="invalid_draft")
    # Check again just before opening, including archive, account and project.
    if not any(item["id"] == thread for item in list_threads(board)["threads"]):
        raise Problem("该对话已不可用，请重新选择。", 409, code="thread_unavailable")
    if sys.platform != "darwin":
        return {"url": "codex://threads/" + thread}
    try:
        result = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", _OPEN_THREAD],
                                input=json.dumps(dict(thread=thread, text=text)).encode("ascii"),
                                cwd="/", env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"},
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=8, check=True)
    except (OSError, subprocess.SubprocessError):
        raise Problem("无法确认目标对话是否已打开，请检查 Codex。", 503, code="chat_unavailable") from None
    mode = result.stdout.strip()
    if mode not in (b"filled", b"copied", b"copy_required", b"check"):
        raise Problem("请检查 Codex 中的草稿。", 503, code="chat_unavailable")
    return {"opened": True, "mode": mode.decode("ascii")}



def open_draft(board, data):
    if not isinstance(data, dict) or data.keys() - {"thread"} != {"id", "version", "text"}:
        raise Problem("请检查笔记和对话草稿。", code="invalid_draft")
    check_version(data)
    text = data["text"]
    if (not isinstance(text, str) or not text.strip() or len(text) > 16000
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]", text)):
        raise Problem("对话草稿须为 1 至 16000 字的有效文本。", code="invalid_draft")

    # connect() verifies the worker's bound instance. Resolve the note on that
    # board only, then release the database before contacting the desktop.
    with closing(board.connect()) as db:
        note = board._note(db, data["id"])
        if note is None:
            raise Problem("找不到这条笔记。", 404)
        if note["version"] != data["version"]:
            raise Problem("笔记已更改，请重新打开后再试。", 409, code="note_conflict")

    if "thread" in data:
        return _existing(board, data["thread"], text)
    query = urlencode({"path": str(board.folder.parent), "prompt": text}, quote_via=quote)
    url = "codex://new?" + query
    if sys.platform != "darwin":
        return {"url": url}
    try:
        subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", _OPEN_CODEX],
                       input=url.encode("ascii"), cwd="/", env={"HOME": str(Path.home()), "PATH": "/usr/bin:/bin"},
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=True)
    except (OSError, subprocess.SubprocessError):
        raise Problem("无法确认 Codex 是否已打开，请检查新对话或复制内容。", 503, code="chat_unavailable") from None
    return {"opened": True}
