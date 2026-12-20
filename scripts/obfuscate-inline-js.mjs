// Obfuscate inline JavaScript in every HTML page (and any standalone .js
// file outside scripts/ and .github/) in place.
//
// Safety choices:
// - External scripts (src=...) and non-JavaScript blocks such as
//   application/ld+json or importmap are left untouched.
// - Global names are NOT renamed, so inline event handlers (onclick=...)
//   and cross-script references keep working.
// - Object keys / property names are NOT renamed.
// - Every file is processed in memory first; nothing is written unless
//   all files obfuscate and compile successfully.
// - Already-obfuscated blocks carry a marker and are skipped, so the
//   script is idempotent.
// - Compute-heavy pages (LIGHT_FILES) use a lighter profile: the strong
//   profile made the FCN Monte Carlo pages take >30s to load.
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import JavaScriptObfuscator from 'javascript-obfuscator';

const ROOT = process.cwd();
const MARKER = '/*obfuscated*/';
const JS_TYPES = new Set([
  '',
  'module',
  'text/javascript',
  'application/javascript',
  'text/ecmascript',
  'application/ecmascript',
]);
const OPTIONS = {
  compact: true,
  controlFlowFlattening: true,
  controlFlowFlatteningThreshold: 0.5,
  deadCodeInjection: false,
  debugProtection: false,
  disableConsoleOutput: false,
  identifierNamesGenerator: 'hexadecimal',
  numbersToExpressions: true,
  renameGlobals: false,
  renameProperties: false,
  rotateStringArray: true,
  seed: 20261220,
  selfDefending: false,
  shuffleStringArray: true,
  simplify: true,
  sourceMap: false,
  splitStrings: true,
  splitStringsChunkLength: 10,
  stringArray: true,
  stringArrayCallsTransform: true,
  stringArrayEncoding: ['base64'],
  stringArrayIndexShift: true,
  stringArrayThreshold: 1,
  stringArrayWrappersChainedCalls: true,
  stringArrayWrappersCount: 2,
  stringArrayWrappersParametersMaxCount: 4,
  stringArrayWrappersType: 'function',
  target: 'browser',
  transformObjectKeys: false,
  unicodeEscapeSequence: false,
};
const LIGHT_FILES = new Set([
  'fcn-tw-valuation.html',
  'fcn-us-valuation.html',
]);
const LIGHT_OPTIONS = {
  ...OPTIONS,
  controlFlowFlattening: false,
  numbersToExpressions: false,
  splitStrings: false,
  stringArrayCallsTransform: false,
  stringArrayWrappersChainedCalls: false,
  stringArrayWrappersCount: 1,
};

function walk(dir, out) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === '.git' || entry.name === 'node_modules') continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else if (entry.isFile()) out.push(full);
  }
  return out;
}

function attrValue(attrs, name) {
  const re = new RegExp('\\b' + name + '\\s*=\\s*(?:"([^"]*)"|\'([^\']*)\'|([^\\s>]+))', 'i');
  const m = attrs.match(re);
  if (!m) return null;
  return m[1] !== undefined ? m[1] : m[2] !== undefined ? m[2] : m[3];
}

function obfuscate(code, label, isModule, options) {
  const result = JavaScriptObfuscator.obfuscate(code, options).getObfuscatedCode();
  if (!isModule) {
    // Compile-only syntax check for classic scripts.
    new vm.Script(result, { filename: label });
  }
  // Keep the HTML parser from ending the block early.
  const safe = result
    .replace(/<\/script/gi, '<\\/script')
    .replace(/<!--/g, '<\\!--');
  return MARKER + safe;
}

const files = walk(ROOT, []).sort();
const outputs = [];
let htmlFiles = 0;
let changedFiles = 0;
let obfuscatedBlocks = 0;
let skippedBlocks = 0;
const typeCounts = {};

for (const file of files) {
  const rel = path.relative(ROOT, file);
  const lower = rel.toLowerCase();
  if (lower.endsWith('.html') || lower.endsWith('.htm')) {
    htmlFiles += 1;
    const light = LIGHT_FILES.has(path.basename(rel));
    const options = light ? LIGHT_OPTIONS : OPTIONS;
    const original = fs.readFileSync(file, 'utf8');
    let blocks = 0;
    const replaced = original.replace(
      /<script\b((?:[^>"']|"[^"]*"|'[^']*')*)>([\s\S]*?)<\/script\s*>/gi,
      (whole, attrs, code) => {
        const type = (attrValue(attrs, 'type') || '').trim().toLowerCase();
        typeCounts[type || '(none)'] = (typeCounts[type || '(none)'] || 0) + 1;
        if (attrValue(attrs, 'src') !== null) { skippedBlocks += 1; return whole; }
        if (!JS_TYPES.has(type)) { skippedBlocks += 1; return whole; }
        if (!code.trim()) { skippedBlocks += 1; return whole; }
        if (code.trimStart().startsWith(MARKER)) { skippedBlocks += 1; return whole; }
        blocks += 1;
        const done = obfuscate(code, rel + ' block ' + blocks, type === 'module', options);
        return '<script' + attrs + '>' + done + '</' + 'script>';
      }
    );
    if (blocks > 0) {
      obfuscatedBlocks += blocks;
      changedFiles += 1;
      outputs.push({ file, rel, content: replaced });
      console.log(rel + ': ' + blocks + ' inline block(s)' +
        (light ? ' [light profile]' : '') + ', ' +
        original.length + ' -> ' + replaced.length + ' chars');
    } else {
      console.log(rel + ': no inline JavaScript to obfuscate');
    }
  } else if (lower.endsWith('.js') &&
             !lower.startsWith('scripts/') &&
             !lower.startsWith('.github/')) {
    const original = fs.readFileSync(file, 'utf8');
    if (!original.trim() || original.trimStart().startsWith(MARKER)) continue;
    const done = obfuscate(original, rel, false, OPTIONS);
    obfuscatedBlocks += 1;
    changedFiles += 1;
    outputs.push({ file, rel, content: done + '\n' });
    console.log(rel + ': standalone file, ' + original.length +
      ' -> ' + done.length + ' chars');
  }
}

console.log('Script tag types seen: ' + JSON.stringify(typeCounts));
console.log('HTML files: ' + htmlFiles + ', files to change: ' + changedFiles +
  ', blocks obfuscated: ' + obfuscatedBlocks + ', blocks skipped: ' + skippedBlocks);

if (obfuscatedBlocks === 0) {
  console.error('Nothing was obfuscated; refusing to continue.');
  process.exit(1);
}

for (const out of outputs) fs.writeFileSync(out.file, out.content);
console.log('Wrote ' + outputs.length + ' file(s).');
