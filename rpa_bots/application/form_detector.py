"""Detect the application form and describe its fields.

A single in-page script collects every fillable control (input / textarea /
select / checkbox / radio / file), resolves a human label for each from
``<label for>``, wrapping labels, ``aria-label(ledby)``, placeholders and the
text around it, and tags the element with ``data-ss-idx`` so the bot can find
it again. Hidden controls (honeypots) are skipped, as are buttons and
password fields - ScholarSync never types a password.
"""
import re

from selenium.webdriver.common.by import By

from .field_mapper import FieldDescriptor

IDX_ATTR = 'data-ss-idx'

DETECT_JS = r"""
const SKIP_TYPES = new Set(['hidden','submit','button','reset','image','password','search']);
const clean = (t) => (t || '').replace(/\s+/g, ' ').trim();

function visible(el) {
  if (el.type === 'file') return true;           // styled file inputs are often hidden
  const st = getComputedStyle(el);
  if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) === 0) return false;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.height > 0;
}

function labelFor(el) {
  let parts = [];
  if (el.labels && el.labels.length) parts = Array.from(el.labels).map(l => l.innerText);
  if (!parts.length) {
    const lb = el.getAttribute('aria-labelledby');
    if (lb) parts = lb.split(/\s+/).map(id => (document.getElementById(id) || {}).innerText || '');
  }
  if (!parts.length) {
    const wrap = el.closest('label');
    if (wrap) parts = [wrap.innerText];
  }
  return clean(parts.join(' ')).slice(0, 300);
}

function nearbyText(el) {
  const fs = el.closest('fieldset');
  if (fs && fs.querySelector('legend')) return clean(fs.querySelector('legend').innerText).slice(0, 300);
  let node = el;
  for (let depth = 0; depth < 3 && node && node.parentElement; depth++, node = node.parentElement) {
    let prev = node.previousElementSibling;
    while (prev) {
      // Never borrow the label that belongs to a different control.
      if (prev.matches('input,select,textarea,button') || prev.querySelector('input,select,textarea,button')) break;
      const t = clean(prev.innerText);
      if (t && t.length < 200) return t;
      prev = prev.previousElementSibling;
    }
    const own = clean(Array.from(node.parentElement.childNodes)
      .filter(n => n.nodeType === 3).map(n => n.textContent).join(' '));
    if (own && own.length < 200) return own;
  }
  return '';
}

function pickScope() {
  let best = null, bestScore = 0;
  for (const f of document.forms) {
    const els = Array.from(f.querySelectorAll('input,textarea,select'))
      .filter(e => !SKIP_TYPES.has((e.type || '').toLowerCase()) && visible(e));
    const hasPassword = !!f.querySelector('input[type=password]');
    let score = els.length + (f.querySelector('input[type=file]') ? 5 : 0);
    if (hasPassword) score -= 3;                 // login / sign-up form, not the application
    if (score > bestScore) { best = f; bestScore = score; }
  }
  return best || document.body;
}

const scope = pickScope();
let n = 0;
const fields = [];
const radioGroups = {};

for (const el of scope.querySelectorAll('input,textarea,select')) {
  const type = (el.type || '').toLowerCase();
  if (el.tagName === 'INPUT' && SKIP_TYPES.has(type)) continue;
  if (el.disabled || el.readOnly) continue;
  if (!visible(el)) continue;

  const idx = n++;
  el.setAttribute('data-ss-idx', idx);
  const label = labelFor(el);
  const d = {
    idx, tag: el.tagName.toLowerCase(), input_type: el.tagName === 'INPUT' ? type : '',
    name: el.getAttribute('name') || '', id: el.id || '', label,
    placeholder: el.getAttribute('placeholder') || '', aria_label: el.getAttribute('aria-label') || '',
    nearby_text: nearbyText(el),
    required: !!(el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label)),
    options: [], visible: true, group_idxs: [],
  };
  if (el.tagName === 'SELECT') {
    d.options = Array.from(el.options).map(o => clean(o.text)).filter(t => t);
  }
  if (type === 'radio') {
    const gname = d.name || ('radio' + idx);
    if (radioGroups[gname]) {                     // merge into one descriptor per group
      const g = radioGroups[gname];
      g.group_idxs.push(idx);
      g.options.push(label || clean(el.value));
      continue;
    }
    d.group_idxs = [idx];
    d.options = [label || clean(el.value)];
    const fsEl = el.closest('fieldset');
    const legend = fsEl && fsEl.querySelector('legend');
    d.label = legend ? clean(legend.innerText) : d.nearby_text;
    radioGroups[gname] = d;
  }
  fields.push(d);
}

const submitCandidates = [];
for (const b of scope.querySelectorAll('button, input[type=submit], input[type=button], [role=button]')) {
  if (!visible(b)) continue;
  const text = clean(b.innerText || b.value || b.getAttribute('aria-label') || '');
  const bi = submitCandidates.length;
  b.setAttribute('data-ss-btn', bi);
  submitCandidates.push({ text, type: (b.type || '').toLowerCase(), tag: b.tagName.toLowerCase(), idx: bi });
}

return {
  scope: scope === document.body ? 'document' : ('form' + (scope.id ? '#' + scope.id : '')),
  fields, buttons: submitCandidates,
};
"""


def _slug(text):
    return re.sub(r'[^a-z0-9]+', '_', (text or '').lower()).strip('_')[:60]


class DetectedForm:
    def __init__(self, scope, fields, buttons):
        self.scope = scope
        self.fields = fields          # list[FieldDescriptor]
        self.buttons = buttons        # list[dict]

    def by_key(self, key):
        return next((f for f in self.fields if f.key == key), None)


class FormDetector:
    def __init__(self, driver):
        self.driver = driver

    def detect(self):
        raw = self.driver.execute_script(DETECT_JS)
        fields, used = [], set()
        for item in raw.get('fields', []):
            desc = FieldDescriptor.from_dict(item)
            base = _slug(desc.name) or _slug(desc.id) or _slug(desc.label) or _slug(desc.placeholder) \
                or f'field_{desc.idx}'
            key, n = base, 2
            while key in used:
                key, n = f'{base}_{n}', n + 1
            used.add(key)
            desc.key = key
            fields.append(desc)
        return DetectedForm(raw.get('scope', 'document'), fields, raw.get('buttons', []))

    def element(self, desc, which=0):
        """The live WebElement for a descriptor (``which`` picks a radio in a group)."""
        idx = desc.group_idxs[which] if desc.group_idxs else desc.idx
        return self.driver.find_element(By.CSS_SELECTOR, f'[{IDX_ATTR}="{idx}"]')
