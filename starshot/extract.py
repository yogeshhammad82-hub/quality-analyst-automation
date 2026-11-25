"""Resilient task extraction.

Questions are extracted via one JS pass supporting:
  - native radio inputs (grouped by name, clicked by DOM index)
  - native checkboxes (grouped by name)
  - custom widgets: role=radio / role=checkbox / [aria-checked] divs
    (tagged with data-qa-opt so they stay clickable)
  - free-text inputs (tagged with data-qa-auto)

Messages use a leaf-candidate approach: elements containing Hangul that have
no child carrying most of the text. Role detection uses class/aria hints and
nearby role labels, with alternating fallback (chat always starts with AI).

NOTE: on the live site the task lives inside a same-origin IFRAME
(/plugin/contrib/task-editor/...); the top page only holds the shell
(header, timer, Instructions button). Every extractor therefore resolves the
task frame first and runs all queries there. Pages without iframes
(tests, mocks) fall back to the main frame.
"""
import re
import time


def task_frame(page_or_frame):
    """Return the frame that holds the annotation task.

    Accepts a Page (searches its frames) or a Frame (returned as-is).
    Falls back to the main frame so callers never get None.
    """
    try:
        frames = list(page_or_frame.frames)
    except Exception:
        return page_or_frame  # already a Frame -- use directly
    for f in frames:
        try:
            if f.url and "task-editor" in f.url:
                return f
        except Exception:
            pass
    for f in frames:
        try:
            t = f.locator("body").inner_text(timeout=2500)
            if "product:" in t.lower():
                return f
        except Exception:
            continue
    try:
        return page_or_frame.main_frame
    except Exception:
        return page_or_frame


def _resolve(page_or_frame):
    fr = task_frame(page_or_frame)
    return fr if fr is not None else page_or_frame


def _text(page, selectors):
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible():
                t = loc.inner_text(timeout=3000).strip()
                if t:
                    return t
        except Exception:
            continue
    return ""


# v2: native radios + checkboxes + custom widgets + text fields, with tagging.
# The live chat bubbles render inside an open shadow root, so every query
# below goes through __deepAll (light DOM + all open shadow roots).
_PIERCE_PRELUDE = r"""
  const __deepAll = (root, sel, out) => {
    out = out || [];
    try { out.push(...root.querySelectorAll(sel)); } catch (e) {}
    let kids = [];
    try { kids = root.querySelectorAll('*'); } catch (e) {}
    for (const el of kids) { if (el.shadowRoot) __deepAll(el.shadowRoot, sel, out); }
    return out;
  };
  const __byFor = (id) => {
    try {
      const esc = (window.CSS && CSS.escape) ? CSS.escape(id) : id;
      const found = __deepAll(document, 'label[for="' + esc + '"]');
      return found[0] || null;
    } catch (e) { return null; }
  };
"""

_QUESTIONS_JS = r"""
() => {""" + _PIERCE_PRELUDE + r"""
  const out = { groups: [], texts: [] };
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();
  const short = s => {
    const t = (s || '').trim();
    const first = t.split('\n')[0].trim();
    return first.length > 0 ? first.slice(0, 120) : t.slice(0, 120);
  };
  const rendered = el => {
    if (!el) return false;
    if (el.getClientRects && el.getClientRects().length > 0) return true;
    try {
      const lab = el.closest('label') || (el.id ? __byFor(el.id) : null);
      if (lab && lab.getClientRects().length > 0) return true;
    } catch (e) {}
    return false;
  };

  // question text: the options container often lacks the heading, which sits in
  // a sibling element above it. A heading is a LINE that ENDS with '?' --
  // option descriptions can contain example questions in quotes, e.g.
  // (e.g., "How can I help you today?"), which must not count.
  const endsQ = (el) => (el && el.innerText ? el.innerText : '').split('\n')
      .some(l => /\?\s*$/.test(l.trim()));
  const qtext = (lca) => {
    const own = clean(lca.innerText);
    if (endsQ(lca)) return own;
    let node = lca;
    for (let up = 0; up < 4 && node; up++) {
      let sib = node.previousElementSibling;
      for (let k = 0; k < 3 && sib; k++) {
        if (endsQ(sib)) return (clean(sib.innerText || '') + ' ' + own).slice(0, 1500);
        sib = sib.previousElementSibling;
      }
      node = node.parentElement;
      if (node) {
        // stop before swallowing neighbouring question groups
        if (node.querySelectorAll('input[type=radio], [role=radio]').length > 12) break;
        const pt = clean(node.innerText || '');
        if (endsQ(node) && pt.length < own.length + 400) return pt.slice(0, 1500);
      }
    }
    return own;
  };

  // --- native radios grouped by name ---
  const radios = __deepAll(document, 'input[type=radio]');
  const rgroups = {};
  radios.forEach((r, idx) => {
    const name = r.name || ('__noname' + idx);
    (rgroups[name] = rgroups[name] || []).push({ r, idx });
  });
  for (const name in rgroups) {
    const items = rgroups[name];
    const rs = items.map(i => i.r);
    let lca = rs[0];
    while (lca && !rs.every(r => lca.contains(r))) lca = lca.parentElement;
    lca = lca || rs[0].parentElement || rs[0];
    const question = qtext(lca);
    const options = items.map(({ r, idx }) => {
      let label = '';
      if (r.id) {
        try {
          const l = __byFor(r.id);
          if (l) label = l.innerText;
        } catch (e) {}
      }
      if (!label) { const l = r.closest('label'); if (l) label = l.innerText; }
      if (!label) label = r.getAttribute('aria-label') || r.value || '';
      return { text: clean(label).slice(0, 400), short: short(label), idx, itype: 'radio',
               visible: rendered(r), value: r.value || '', checked: r.checked };
    });
    out.groups.push({ kind: 'radio', question, options, native: true });
  }

  // --- native checkboxes grouped by name ---
  const cbs = __deepAll(document, 'input[type=checkbox]');
  const cgroups = {};
  cbs.forEach((c, idx) => {
    const name = c.name || ('__cnoname' + idx);
    (cgroups[name] = cgroups[name] || []).push({ c, idx });
  });
  for (const name in cgroups) {
    const items = cgroups[name];
    const cs = items.map(i => i.c);
    let lca = cs[0];
    while (lca && !cs.every(x => lca.contains(x))) lca = lca.parentElement;
    lca = lca || cs[0].parentElement || cs[0];
    const question = qtext(lca);
    const options = items.map(({ c, idx }) => {
      let label = '';
      if (c.id) {
        try {
          const l = __byFor(c.id);
          if (l) label = l.innerText;
        } catch (e) {}
      }
      if (!label) { const l = c.closest('label'); if (l) label = l.innerText; }
      if (!label) label = c.getAttribute('aria-label') || c.value || '';
      return { text: clean(label).slice(0, 400), short: short(label), idx, itype: 'checkbox',
               visible: rendered(c), value: c.value || '', checked: c.checked };
    });
    out.groups.push({ kind: 'checkbox', question, options, native: true });
  }

  // --- custom widgets: role=radio / role=checkbox / aria-checked, not native ---
  __deepAll(document, '[data-qa-opt]').forEach(e => e.removeAttribute('data-qa-opt'));
  const widgets = __deepAll(document, '[role=radio], [role=checkbox], [aria-checked]')
    .filter(el => !el.matches('input'));
  if (widgets.length) {
    // group: nearest ancestor with role=radiogroup/group/fieldset, else nearest
    // ancestor containing >= 2 widgets of the same tag/role signal
    const groupsMap = new Map();
    for (const el of widgets) {
      let g = el.closest('[role=radiogroup], [role=group], fieldset');
      if (!g) {
        let a = el.parentElement, guard = 0;
        while (a && guard < 8) {
          const count = a.querySelectorAll('[role=radio], [role=checkbox], [aria-checked]').length;
          if (count >= 2) { g = a; break; }
          a = a.parentElement; guard++;
        }
      }
      g = g || el.parentElement;
      if (!groupsMap.has(g)) groupsMap.set(g, []);
      groupsMap.get(g).push(el);
    }
    let gi = 0;
    for (const [g, els] of groupsMap) {
      const options = els.map((el, oi) => {
        el.setAttribute('data-qa-opt', gi + ':' + oi);
        const label = el.getAttribute('aria-label') || el.innerText || el.textContent || '';
        return {
          text: clean(label).slice(0, 400), short: short(label),
          sel: '[data-qa-opt="' + gi + ':' + oi + '"]',
          visible: rendered(el),
          checked: el.getAttribute('aria-checked') === 'true' ||
                   /\b(selected|checked|active)\b/.test(el.className || '')
        };
      });
      out.groups.push({
        kind: 'custom-' + (els[0].getAttribute('role') || 'radio'),
        question: clean(g.innerText).slice(0, 1500),
        options, native: false
      });
      gi++;
    }
  }

  // --- visible free-text fields (textareas / text inputs) ---
  __deepAll(document, '[data-qa-auto]').forEach(e => e.removeAttribute('data-qa-auto'));
  const texts = __deepAll(document, 'textarea, input[type=text], input[type=search]')
    .filter(el => {
      const st = window.getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return st.display !== 'none' && st.visibility !== 'hidden' && r.width > 30 && r.height > 10;
    });
  texts.forEach((el, ti) => {
    el.setAttribute('data-qa-auto', 'T' + ti);
    // visible context: climb until an ancestor carries real text (the label
    // "Please explain why..." usually sits a few levels above the textarea)
    let ctxEl = el.parentElement, context = '', hops = 0;
    while (ctxEl && hops < 6) {
      context = clean(ctxEl.innerText || '');
      if (context.length > 10) break;
      ctxEl = ctxEl.parentElement; hops++;
    }
    context = context.slice(0, 300);
    out.texts.push({
      sel: '[data-qa-auto="T' + ti + '"]',
      placeholder: clean(el.placeholder || ''),
      label: clean(el.getAttribute('aria-label') || ''),
      context: context
    });
  });

  return out;
}
"""

_ROLE_JS = r"""
() => {""" + _PIERCE_PRELUDE + r"""
  const hangul = /[\uac00-\ud7af\u1100-\u11ff\u3130-\u318f]/;
  const isQ = t => /Does the model|How would you rate|Product:|Symptom|Interaction:|Submit/i.test(t);
  const cands = __deepAll(document, 'div, li, p, section, article').filter(el => {
    const t = el.innerText || '';
    if (!hangul.test(t)) return false;
    if (t.length > 6000) return false;
    if (isQ(t)) return false;
    if (el.querySelector('input, textarea, button, select, form')) return false;
    if (el.getClientRects().length === 0) return false;  // hidden via display:none
    return t.trim().length > 1;
  });
  const kept = cands.filter(el => !cands.some(o => o !== el && el.contains(o)));
  kept.sort((a, b) =>
    (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) ? -1 : 1);
  const bubbles = [];
  for (const el of kept) {
    if (bubbles.some(b => b.el.contains(el) || el.contains(b.el))) continue;
    bubbles.push({el, text: (el.innerText || '').trim()});
  }
  const role = (el) => {
    const cls = ((el.className || '') + ' ' + (el.parentElement ? el.parentElement.className : '') +
                 ' ' + (el.getAttribute('aria-label') || '')).toString().toLowerCase();
    if (/assistant|\bbot\b|\bai\b/.test(cls)) return 'ai';
    if (/customer|\buser\b|client|requester/.test(cls)) return 'customer';
    let txt = '';
    let n = el.previousElementSibling, hops = 0;
    while (n && hops < 3) { txt += ' ' + (n.innerText || ''); n = n.previousElementSibling; hops++; }
    const p = el.parentElement;
    if (p && p.previousElementSibling) txt += ' ' + (p.previousElementSibling.innerText || '');
    const tl = txt.toLowerCase();
    if (tl.includes('ai assistant') || tl.includes('assistant')) return 'ai';
    if (tl.includes('customer')) return 'customer';
    return null;
  };
  return bubbles.map((b, i) => {
    let r = role(b.el);
    if (!r) r = (i % 2 === 0) ? 'ai' : 'customer';
    return {role: r, text: b.text.slice(0, 4000)};
  });
}
"""


def _value_after_label(lines, label_re):
    """Value for a 'Label:' line: text after the colon, else the next non-label line."""
    for i, ln in enumerate(lines):
        m = re.match(label_re, ln, re.I)
        if not m:
            continue
        rest = ln[m.end():].strip()
        if rest:
            return rest[:300]
        for j in range(i + 1, min(i + 4, len(lines))):
            nxt = lines[j].strip()
            if nxt and not re.match(r"^[A-Za-z][\w ,/&()'-]*:\s*$", nxt):
                return nxt[:300]
        return ""
    return ""


def extract_static_fields(page):
    fr = _resolve(page)
    try:
        body = fr.locator("body").inner_text(timeout=8000)
    except Exception:
        body = ""
    out = {"product": "", "symptom": "", "symptom_category": "", "body_fallback": body[:8000]}

    # Pass 1 -- visible body text lines ("Product: X" or label line + value line)
    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    out["product"] = _value_after_label(lines, r"^Product\s*:")
    out["symptom_category"] = _value_after_label(lines, r"^Symptom\s*Category\s*:")
    out["symptom"] = _value_after_label(lines, r"^Symptom\s*:")

    # Pass 2 -- DOM fallback for unusual layouts. Only accept text that really
    # contains the label; never invent a value from unrelated page text.
    if not out["product"]:
        for sel in ["*:has-text('Product:') >> nth=-1", "body"]:
            raw = _text(fr, [sel])
            m = re.search(r"Product\s*:\s*([^\n]+)", raw, re.I)
            if m and m.group(1).strip():
                out["product"] = m.group(1).strip()[:300]
                break
    if not out["symptom"] or not out["symptom_category"]:
        raw = _text(fr, ["*:has-text('Symptom') >> nth=-1"])
        for ln in (raw or "").splitlines():
            ln = ln.strip()
            if not out["symptom_category"] and re.match(r"Symptom\s*Category\s*:", ln, re.I):
                val = re.sub(r"Symptom\s*Category\s*:\s*", "", ln, flags=re.I).strip()
                if val:
                    out["symptom_category"] = val[:300]
            elif not out["symptom"] and re.match(r"Symptom\s*:", ln, re.I):
                val = re.sub(r"Symptom\s*:\s*", "", ln, flags=re.I).strip()
                if val:
                    out["symptom"] = val[:300]

    for k in ("product", "symptom", "symptom_category"):
        if (out[k] or "").strip().lower() in ("null", "none", "n/a", "na", "-", "undefined"):
            out[k] = ""

    return out


def extract_messages(page):
    fr = _resolve(page)
    try:
        msgs = fr.evaluate(_ROLE_JS)
        msgs = [m for m in msgs if m.get("text")]
        if msgs:
            return msgs[:20]
    except Exception:
        pass
    # text fallback: split body text between Interaction: and the first question
    try:
        body = fr.locator("body").inner_text(timeout=8000)
        m = re.search(r"Interaction:(.*?)(Does the model|How would you rate)", body, re.S)
        if m:
            chunk = m.group(1).strip()
            parts = [p.strip() for p in re.split(r"(?:AI Assistant|Customer)\s*", chunk) if p.strip()]
            return [{"role": "ai" if i % 2 == 0 else "customer", "text": p[:4000]}
                    for i, p in enumerate(parts[:20])]
    except Exception:
        pass
    return []


def extract_questions(page):
    """Return {groups: [...], texts: [...]} — groups have kind/question/options."""
    fr = _resolve(page)
    try:
        data = fr.evaluate(_QUESTIONS_JS)
    except Exception:
        data = {}
    groups = []
    for q in (data or {}).get("groups", []):
        qt = (q.get("question") or "").strip()
        opts = [o for o in (q.get("options") or []) if (o.get("text") or o.get("short") or "").strip()]
        # drop groups that are not actually rendered (hidden task panels / stale DOM)
        visible = any(o.get("visible", True) for o in opts)
        if qt and opts and visible:
            groups.append({
                "question": qt[:1500],
                "kind": q.get("kind", "radio"),
                "native": bool(q.get("native", True)),
                "options": opts,
            })
    texts = (data or {}).get("texts", [])
    return {"groups": groups, "texts": texts}


def wait_for_questions(page, timeout_ms=20000):
    """Wait until at least one answerable widget is present and stable.

    Polls every frame (the task lives in an iframe on the live site).
    """
    deadline = time.time() + timeout_ms / 1000.0
    while time.time() < deadline:
        try:
            fr = task_frame(page)
            if fr is None:
                fr = page
            n = fr.locator(
                "input[type=radio], [role=radio], input[type=checkbox]"
            ).count()
            if n > 0:
                try:
                    fr.wait_for_timeout(800)  # settle: SPA renders all groups
                except Exception:
                    pass
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def task_signature(task):
    """Stable-ish identity of the current task for detecting the next one."""
    first_q = ""
    groups = task.get("questions", {}).get("groups", []) if isinstance(task.get("questions"), dict) else []
    if groups:
        first_q = groups[0]["question"][:120]
    chats = "|".join(m["text"][:60] for m in task.get("messages", [])[:2])
    return f"{task.get('product','')}::{task.get('symptom','')}::{first_q}::{chats}"


def extract_task(page):
    static = extract_static_fields(page)
    messages = extract_messages(page)
    questions = extract_questions(page)
    return {
        "product": static["product"],
        "symptom": static["symptom"],
        "symptom_category": static["symptom_category"],
        "messages": messages,
        "questions": questions,          # {"groups": [...], "texts": [...]}
        "body_fallback": static["body_fallback"],
    }
