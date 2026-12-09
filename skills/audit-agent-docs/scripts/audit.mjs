#!/usr/bin/env node
// Mechanical checks for SKILL.md files and CLAUDE.md files.
// Reports only what a script can decide; judgement calls stay with the reader.
//
//   node audit.mjs skills <dir>...    audit each skill directory or its immediate children
//   node audit.mjs claude <file>...   audit each CLAUDE.md
//   node audit.mjs both  --skills <dir>... --claude <file>...

import fs from "node:fs";
import path from "node:path";
import { execFileSync } from "node:child_process";

const KNOWN_FRONTMATTER = new Set([
  "name",
  "description",
  "argument-hint",
  "allowed-tools",
  "disable-model-invocation",
  "license",
  "compatibility",
  "metadata",
  "model",
]);

const MAX_NAME = 64;
const MAX_DESCRIPTION = 1024;
const MAX_BODY_LINES = 500;
const MAX_BODY_WORDS = 5000;
const TOC_REQUIRED_OVER_LINES = 100;
const LONG_PARENTHETICAL_WORDS = 25;
const SHINGLE_SIZE = 6;
const NEAR_DUPLICATE_RATIO = 0.5;

// Repo scanning, for the stale-reference and duplicated-guard checks.
//
// What to skip comes from the repo's own ignore rules rather than a list here,
// since every project names its build output differently. The fallback applies
// only when the tree is not under version control.
const FALLBACK_SKIP_DIRS = new Set([
  "node_modules", ".git", "dist", "build", "target", "vendor", "__pycache__",
]);

// Formats that declare no identifiers but would consume the read budget. This
// is a denylist, not an allowlist, so a source extension nobody thought to add
// is still read rather than silently passed over.
const NON_SOURCE_EXT = new Set([
  ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg", ".pdf", ".mp3",
  ".mp4", ".mov", ".wav", ".woff", ".woff2", ".ttf", ".otf", ".zip", ".gz",
  ".tar", ".exe", ".dll", ".so", ".dylib", ".bin", ".wasm", ".pyc", ".class",
  ".jar", ".lock", ".csv", ".tsv", ".map",
]);
const MAX_SCAN_BYTES = 24 * 1024 * 1024;
const GUARD_NAME = /^[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+$/;

const findings = [];

const SUPERSEDED = /\b(older name|old name|formerly|previously|used to be|we decided against|no longer (uses|does|needs|has|is called)|(was|has been) (renamed|replaced|moved)|renamed (from|to))\b/gi;

function report(level, target, rule, detail) {
  findings.push({ level, target, rule, detail });
}

function splitFrontmatter(text) {
  const lines = text.split(/\r?\n/);
  if (lines[0] !== "---") return { frontmatter: null, body: text, bodyOffset: 0 };
  const end = lines.indexOf("---", 1);
  if (end === -1) return { frontmatter: null, body: text, bodyOffset: 0 };
  return {
    frontmatter: lines.slice(1, end),
    body: lines.slice(end + 1).join("\n"),
    bodyOffset: end + 1,
  };
}

// Enough YAML for the frontmatter shapes a SKILL.md uses: scalar values,
// quoted strings, and values continued on following indented lines.
function parseFrontmatter(lines, target) {
  const out = Object.create(null);
  let key = null;
  for (const line of lines) {
    const m = /^([A-Za-z0-9_-]+):\s*(.*)$/.exec(line);
    if (m && !/^\s/.test(line)) {
      key = m[1];
      out[key] = [m[2]];
    } else if (/^[^\s#]/.test(line)) {
      key = null;
    } else if (key && /^\s+\S/.test(line)) {
      out[key].push(line.trim());
    }
  }
  const colonSeparator = /:(?:[ \t]|$)/;
  for (const k of Object.keys(out)) {
    const valueLines = out[k];
    const contentLines = valueLines.map((line) => line.split(/(?:^|[ \t])#/, 1)[0]);
    const firstValueLine = contentLines.findIndex(Boolean);
    const firstValue = contentLines[firstValueLine] ?? "";
    // An indented first line can start a mapping or sequence.
    const blockCollection = firstValueLine > 0 && (colonSeparator.test(firstValue) || /^[-?](?:[ \t]|$)/.test(firstValue));
    const plainScalar = !blockCollection && /^[^"'\[{|>!&*#]/.test(firstValue);
    const hasInvalidColon = plainScalar && contentLines.some((line) => colonSeparator.test(line));
    if (hasInvalidColon) {
      report("error", target, "frontmatter-unquoted-colon", `Quote the "${k}" value when a colon precedes whitespace or ends a line.`);
    }
    out[k] = valueLines.join(" ").trim().replace(/^["'](.*)["']$/s, "$1").trim();
  }
  return out;
}

function words(s) {
  return s.split(/\s+/).filter(Boolean).length;
}

function stripCode(text) {
  return text.replace(/```[\s\S]*?```/g, "").replace(/`[^`\n]*`/g, "");
}

// Quoted material is what a document shows, not what it says. A skill whose
// subject is writing has to quote the writing it forbids, so the rule that
// defines a ban trips its own check when the quotation counts against it.
// Code spans are already gone by the time this runs. What is left is the block
// quote and the quoted phrase, the two ways prose carries a sentence it did not
// write. A quoted phrase is held to one line so a stray quote mark cannot
// swallow the rest of the file.
function stripQuoted(text) {
  return text
    .split(/\r?\n/)
    .filter((l) => !/^\s{0,3}>/.test(l))
    .join("\n")
    .replace(/"[^"\n]{0,200}"/g, " ");
}

function localLinks(text) {
  const out = new Set();
  for (const m of text.matchAll(/\[[^\]]*\]\(([^)]+)\)/g)) {
    const href = m[1].trim();
    if (/^[a-z]+:/i.test(href) || href.startsWith("#")) continue;
    // `![name](url)` and friends are placeholders in a template, not links.
    if (!/[./]/.test(href)) continue;
    out.add(href.split("#")[0]);
  }
  return [...out];
}

// A word in capitals is shouting only if the same word appears in lower case
// somewhere in the document. Acronyms and identifiers never do, so they pass
// without needing an allowlist to maintain.
function shoutedWords(prose) {
  const lower = new Set(prose.toLowerCase().match(/\b[a-z]{2,}\b/g) || []);
  const hits = [];
  for (const m of prose.matchAll(/\b[A-Z]{2,}\b(?!\.[a-z])/g)) {
    const w = m[0];
    const others = [...prose.matchAll(new RegExp(`\\b${w}\\b`, "g"))].length;
    const lowerCount = [...prose.matchAll(new RegExp(`\\b${w.toLowerCase()}\\b`, "g"))].length;
    if (lower.has(w.toLowerCase()) && lowerCount >= others) hits.push(w);
  }
  return hits;
}

function normalise(s) {
  return s.toLowerCase().replace(/[^a-z0-9 ]/g, " ").replace(/\s+/g, " ").trim();
}

// Checks on what a document says. They run on SKILL.md and on every Markdown
// file it names, and `where` prefixes the detail with the file a finding is in.
function contentChecks(t, body, where) {
  const prose = stripCode(body);
  // Wording checks judge claims a document makes in its own voice, so they read
  // past whatever it is only quoting. Path and link checks still read quotes.
  const unquoted = stripQuoted(prose);
  const shouted = shoutedWords(unquoted);
  if (shouted.length) {
    const counted = [...new Set(shouted)].map((w) => `${w}(${shouted.filter((x) => x === w).length})`);
    report("warn", t, "shouting", `${where}${shouted.length} words capitalised for emphasis: ${counted.join(" ")}`);
  }
  for (const m of body.matchAll(/`([^`\n]*\\[^`\n]*)`/g)) {
    const span = m[1];
    // Only skill-relative paths need forward slashes. An absolute Windows path
    // belongs to machine-path, a shell variable is not a path yet, and a regex
    // is not a path at all.
    if (/^[A-Za-z]:\\|\$env:|%[A-Z_]+%/.test(span)) continue;
    if (/\\[dwsbnrt.\-+*?()[\]{}|^$]/.test(span)) continue;
    if (/[A-Za-z0-9_.-]\\[A-Za-z0-9_.-]/.test(span))
      report("warn", t, "windows-path", `${where}relative path uses backslashes: \`${span}\``);
  }
  // A path that names one machine, one user or one install location fails on
  // every other machine. A placeholder for the skill's own location leaves the
  // reader to search the filesystem for it. The harness reports that location
  // when it loads the skill, so a skill names its own files from there. A `..`
  // from there follows a linked skill into its own repository.
  const machinePaths = [
    [/(?<![A-Za-z])[A-Za-z]:[\\/](?![^\s`'">|*?]*<)(?!(?:Windows|Program Files(?: \(x86\))?|ProgramData)(?:[\\/]|$))[^\s`'"<>|*?]+/gi, "an absolute drive path outside the system directories"],
    [/(?<![\w.$}:])\/(?:Users|home)\/(?![<$])[^\s`'"\/]+/g, "a named user's home directory"],
    [/(?<![\w$])(?:~|\$HOME|\$\{HOME\})\/(?![.<$])[A-Za-z][^\s`'"]*/g, "a folder inside a home directory"],
    [/(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%|\$env:USERPROFILE)[\\/]\.(?:claude|codex|agents)[\\/]skills[\\/][\w-]+/g, "an install location for a skill"],
    [/<(?:this (?:dir|directory)|this skill'?s (?:dir|directory)|skill[ _-]?dir(?:ectory)?|directory (?:containing|holding|of) this SKILL\.md)>/gi, "a placeholder for the skill's own location"],
    [/\$\{?SKILL_DIR\}?[\\/]\.\.(?=[\\/`"'\s]|$)/g, "a parent of the skill directory, which a linked skill resolves inside its own repository"],
  ];
  for (const [pattern, what] of machinePaths) {
    for (const m of body.matchAll(pattern)) report("error", t, "machine-path", `${where}${what}: \`${m[0]}\``);
  }
  for (const m of unquoted.matchAll(/\b(keep them identical|source of truth for the|bump .{0,20}quarterly|last reviewed)\b/gi)) {
    report("warn", t, "hand-maintained-sync", `${where}"${m[0]}" makes currency depend on someone remembering`);
  }
  const dated = [...unquoted.matchAll(/\b(as of|currently|recently|new in|since version|20\d\d-\d\d-\d\d|confirmed 20\d\d)\b/gi)];
  if (dated.length) report("info", t, "time-sensitive", `${where}${dated.length} time-sensitive phrases: ${[...new Set(dated.map((x) => x[0]))].join(", ")}`);
  checkSuperseded(t, unquoted, where);
}

// The skills in this run: each real directory, mapped to the path the run named.
const auditSet = new Map();
// The folders that hold the skills in this run, each ending in a separator.
const runRoots = new Set();
// Each named file gets its content checks once per run, whichever skill reaches it.
const checkedFiles = new Set();
let sharedCount = 0;

// Real paths of the Markdown files a document names, by a link or by a path in
// a code span. A link resolves from the document's folder, as Markdown does. A
// code-span path resolves from there or from the skill's folder.
function namedMarkdown(docDir, body, skillDir) {
  const tries = localLinks(body).map((rel) => [path.resolve(docDir, rel)]);
  for (const m of body.matchAll(/`(\$\{?SKILL_DIR\}?\/|\.\/)?([\w.\/-]+\.md)`/g)) {
    const rel = m[2];
    tries.push(m[1] && m[1] !== "./" ? [path.resolve(skillDir, rel)] : [path.resolve(docDir, rel), path.resolve(skillDir, rel)]);
  }
  const out = [];
  for (const options of tries) {
    const target = options.find((p) => p.endsWith(".md") && fs.existsSync(p) && fs.statSync(p).isFile());
    if (target) out.push(fs.realpathSync(target));
  }
  return out;
}

// The nearest folder above a file that holds a SKILL.md, or null.
function ownerSkill(file) {
  for (let d = path.dirname(file); ; d = path.dirname(d)) {
    if (fs.existsSync(path.join(d, "SKILL.md"))) return fs.realpathSync(d);
    if (path.dirname(d) === d) return null;
  }
}

function auditSkill(dir) {
  const name = path.basename(path.resolve(dir));
  let skillPath = path.join(dir, "SKILL.md");
  const t = `skill:${name}`;

  if (!fs.existsSync(skillPath)) {
    report("error", t, "missing-skill-md", `no SKILL.md in ${dir}`);
    return;
  }
  // A skill is often installed as a symlink into the skills folder. A link like
  // `../references/models.md` resolves from the directory the symlink points at,
  // so measure from there rather than lexically from the link's location.
  dir = fs.realpathSync(dir);
  skillPath = path.join(dir, "SKILL.md");
  if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(name)) {
    report("error", t, "directory-name", "directory name is not kebab-case");
  }

  const text = fs.readFileSync(skillPath, "utf8");
  const { frontmatter, body } = splitFrontmatter(text);
  if (!frontmatter) {
    report("error", t, "frontmatter-missing", "no --- delimited YAML frontmatter");
    return;
  }
  const fm = parseFrontmatter(frontmatter, t);

  // name
  if (!fm.name) report("error", t, "name-missing", "no name field");
  else {
    if (fm.name !== name) report("error", t, "name-mismatch", `name "${fm.name}" != directory "${name}"`);
    if (fm.name.length > MAX_NAME) report("error", t, "name-too-long", `${fm.name.length} > ${MAX_NAME}`);
    if (!/^[a-z0-9-]+$/.test(fm.name)) report("error", t, "name-charset", "must be lowercase letters, numbers, hyphens");
    if (/claude|anthropic/i.test(fm.name)) report("error", t, "name-reserved", 'contains "claude" or "anthropic"');
  }

  // description
  const d = fm.description || "";
  if (!d) report("error", t, "description-missing", "no description field");
  else {
    if (d.length > MAX_DESCRIPTION) report("error", t, "description-too-long", `${d.length} > ${MAX_DESCRIPTION} chars`);
    if (/[<>]/.test(d)) report("error", t, "description-xml", "contains angle brackets");
    if (/^(I |I'|You |Your )/.test(d) || /\bI can help\b/i.test(d))
      report("warn", t, "description-person", "not written in third person");
    if (!/\b(use when|when the user|use this|whenever)\b/i.test(d))
      report("warn", t, "description-no-trigger", "states what it does but not when to use it");
    if (d.length < 80) report("warn", t, "description-thin", `${d.length} chars, likely too few trigger terms`);
  }

  for (const k of Object.keys(fm)) {
    if (!KNOWN_FRONTMATTER.has(k)) report("warn", t, "frontmatter-unknown", `unrecognised field "${k}"`);
  }

  // body size
  const bodyLines = body.split(/\r?\n/).length;
  if (bodyLines > MAX_BODY_LINES) report("error", t, "body-too-long", `${bodyLines} lines > ${MAX_BODY_LINES}`);
  else if (bodyLines > MAX_BODY_LINES * 0.8) report("warn", t, "body-near-limit", `${bodyLines} lines`);
  const bodyWords = words(stripCode(body));
  if (bodyWords > MAX_BODY_WORDS) report("warn", t, "body-wordy", `${bodyWords} words > ${MAX_BODY_WORDS}`);

  contentChecks(t, body, "");

  // A README beside SKILL.md is a second entry point, and a reader has no order
  // between them. A README that SKILL.md names is an ordinary reference file one
  // hop away, so the rule only fires on the unnamed kind.
  if (fs.existsSync(path.join(dir, "README.md")) && !body.includes("README.md"))
    report("warn", t, "readme-in-skill", "README.md inside the skill folder that SKILL.md never names");

  // An agent reads every file that SKILL.md sends it to as instructions, and
  // every file those send it to, so each gets the same content checks. A file
  // inside a skill in this run reports under that skill. Any other file reports
  // under its own ref: target. An audited skill's SKILL.md is its own audit.
  // Only a file in a skills folder of this run leads onward, and only to another
  // such file. A file outside them, such as a note or a saved record, is checked
  // only when SKILL.md names it directly. The rule depends on the file alone, so
  // the order the skills run in cannot change what is checked.
  const inTree = (f) => [...runRoots].some((r) => f.startsWith(r));
  const queue = namedMarkdown(dir, body, dir);
  checkedFiles.add(skillPath);
  while (queue.length) {
    const real = queue.shift();
    if (checkedFiles.has(real)) continue;
    checkedFiles.add(real);
    const owner = ownerSkill(real);
    const inRun = owner !== null && auditSet.has(owner);
    if (inRun && path.basename(real) === "SKILL.md") continue;
    const { body: subBody } = splitFrontmatter(fs.readFileSync(real, "utf8"));
    if (inRun) {
      contentChecks(`skill:${path.basename(path.resolve(auditSet.get(owner)))}`, subBody, `${path.relative(owner, real).replace(/\\/g, "/")}: `);
    } else {
      const rt = `ref:${path.relative(path.dirname(dir), real).replace(/\\/g, "/")}`;
      contentChecks(rt, subBody, "");
      report("stat", rt, "size", `${subBody.split(/\r?\n/).length} lines, first named by skill:${name}`);
      sharedCount++;
    }
    if (inTree(real)) queue.push(...namedMarkdown(path.dirname(real), subBody, owner ?? dir).filter(inTree));
  }

  // progressive disclosure and reference depth
  const referenced = localLinks(body);
  for (const rel of referenced) {
    const target = path.resolve(dir, rel);
    if (!fs.existsSync(target)) {
      report("error", t, "dangling-link", `SKILL.md links to missing ${rel}`);
      continue;
    }
    if (!target.startsWith(path.resolve(dir))) continue;
    // A link may name a directory, which the unreferenced-file check treats as
    // pointing at everything in it. There is no body to measure.
    if (fs.statSync(target).isDirectory()) continue;
    const sub = fs.readFileSync(target, "utf8");
    const subLines = sub.split(/\r?\n/).length;
    if (subLines > TOC_REQUIRED_OVER_LINES && !/^##\s*(contents|table of contents)/im.test(sub))
      report("warn", t, "reference-no-toc", `${rel} is ${subLines} lines with no contents list`);
    for (const deep of localLinks(sub)) {
      const deepTarget = path.resolve(path.dirname(target), deep);
      if (deepTarget.startsWith(path.resolve(dir)) && deepTarget !== path.resolve(skillPath))
        report("warn", t, "reference-depth", `${rel} links onward to ${deep}, two hops from SKILL.md`);
    }
  }

  // files present but never pointed at
  const bundled = [];
  (function walk(p) {
    for (const e of fs.readdirSync(p, { withFileTypes: true })) {
      const full = path.join(p, e.name);
      if (e.isDirectory()) walk(full);
      else if (full !== skillPath) bundled.push(path.relative(dir, full).replace(/\\/g, "/"));
    }
  })(dir);
  for (const f of bundled) {
    if (f.endsWith(".meta")) continue;
    // A skill that names a directory (`entries/`) has pointed at everything in it.
    const dirNamed = f.includes("/") && body.includes(f.slice(0, f.lastIndexOf("/") + 1));
    if (!dirNamed && !body.includes(f) && !body.includes(path.basename(f)))
      report("info", t, "unreferenced-file", `${f} is bundled but never named in SKILL.md`);
  }

  skillBodies.push({ name, prose: normalise(stripCode(body)) });
  report("stat", t, "size", `${bodyLines} lines, ${bodyWords} words, description ${d.length} chars, ${bundled.length} bundled files`);
}

// Two skills carrying the same block of text have two places to update and one
// that will be forgotten. Report the longest run of identical wording per pair.
const skillBodies = [];
const DUPLICATE_RUN_WORDS = 25;

function crossSkillDuplicates() {
  for (let a = 0; a < skillBodies.length; a++) {
    for (let b = a + 1; b < skillBodies.length; b++) {
      const wa = skillBodies[a].prose.split(" ");
      const wb = new Set();
      const wbWords = skillBodies[b].prose.split(" ");
      for (let i = 0; i + DUPLICATE_RUN_WORDS <= wbWords.length; i++)
        wb.add(wbWords.slice(i, i + DUPLICATE_RUN_WORDS).join(" "));
      let longest = "";
      for (let i = 0; i + DUPLICATE_RUN_WORDS <= wa.length; i++) {
        const run = wa.slice(i, i + DUPLICATE_RUN_WORDS).join(" ");
        if (!wb.has(run)) continue;
        let end = i + DUPLICATE_RUN_WORDS;
        while (end < wa.length && wb.has(wa.slice(end - DUPLICATE_RUN_WORDS + 1, end + 1).join(" "))) end++;
        const full = wa.slice(i, end).join(" ");
        if (full.length > longest.length) longest = full;
      }
      if (longest)
        report(
          "warn",
          `skill:${skillBodies[a].name} + ${skillBodies[b].name}`,
          "duplicated-across-skills",
          `${longest.split(" ").length} identical words: "${longest.slice(0, 80)}..."`
        );
    }
  }
}

// Paths the repo's own ignore rules already exclude, so build output and caches
// are skipped without this script guessing what a project calls them. Null when
// the tree is not a checkout, which is what sends the walk to the fallback.
function ignoredPaths(root) {
  try {
    const out = execFileSync(
      "git",
      ["-C", root, "ls-files", "-z", "--directory", "--others", "--ignored", "--exclude-standard"],
      { encoding: "utf8", maxBuffer: 64 * 1024 * 1024, stdio: ["ignore", "pipe", "ignore"] }
    );
    return new Set(out.split("\0").filter(Boolean).map((p) => p.replace(/\/$/, "")));
  } catch {
    return null;
  }
}

// Every identifier defined anywhere in the repo's source, read once and capped
// so a large repository cannot stall the audit.
let repoIndex = null;

function indexRepo(root) {
  if (repoIndex && repoIndex.root === root) return repoIndex;
  const names = new Set();
  const basenames = new Set();
  const paths = new Set();
  const exts = new Set();
  let bytes = 0;
  const ignored = ignoredPaths(root);
  const skipDir = (rel, name) =>
    name === ".git" || (ignored ? ignored.has(rel) : FALLBACK_SKIP_DIRS.has(name));
  // Names first, for every file and directory. Cheap, and it is what the
  // stale-reference check needs; only source files get read for identifiers.
  // Junctions and symlinks are followed, because linked-in packages are where a
  // lot of referenced docs live. The realpath set stops a link loop.
  const visited = new Set();
  (function walkNames(dir) {
    let real;
    try {
      real = fs.realpathSync(dir);
    } catch {
      return;
    }
    if (visited.has(real)) return;
    visited.add(real);
    let entries;
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const e of entries) {
      const full = path.join(dir, e.name);
      const rel = path.relative(root, full).replace(/\\/g, "/");
      let isDir = e.isDirectory();
      if (!isDir && e.isSymbolicLink()) {
        try {
          isDir = fs.statSync(full).isDirectory();
        } catch {
          isDir = false;
        }
      }
      if (isDir) {
        if (skipDir(rel, e.name)) continue;
        paths.add(rel + "/");
        basenames.add(e.name + "/");
        walkNames(full);
      } else {
        if (ignored && ignored.has(rel)) continue;
        paths.add(rel);
        basenames.add(e.name);
        const ext = path.extname(e.name).slice(1).toLowerCase();
        if (ext) exts.add(ext);
      }
    }
  })(root);
  const read = new Set();
  (function walk(dir) {
    if (bytes > MAX_SCAN_BYTES) return;
    let real;
    try {
      real = fs.realpathSync(dir);
    } catch {
      return;
    }
    if (read.has(real)) return;
    read.add(real);
    let entries;
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const e of entries) {
      if (bytes > MAX_SCAN_BYTES) return;
      const full = path.join(dir, e.name);
      const rel = path.relative(root, full).replace(/\\/g, "/");
      let isDir = e.isDirectory();
      if (!isDir && e.isSymbolicLink()) {
        try {
          isDir = fs.statSync(full).isDirectory();
        } catch {
          isDir = false;
        }
      }
      if (isDir) {
        if (!skipDir(rel, e.name)) walk(full);
        continue;
      }
      if (ignored && ignored.has(rel)) continue;
      if (NON_SOURCE_EXT.has(path.extname(e.name).toLowerCase())) continue;
      let content;
      try {
        const st = fs.statSync(full);
        if (st.size > 2 * 1024 * 1024) continue;
        bytes += st.size;
        content = fs.readFileSync(full, "utf8");
      } catch {
        continue;
      }
      // Anything still binary at this point declares nothing worth indexing.
      if (content.includes("\0")) continue;
      names.add(path.basename(e.name, path.extname(e.name)));
      for (const m of content.matchAll(
        /\b(?:class|interface|struct|def|func|function|type|enum)\s+([A-Za-z_][A-Za-z0-9_]*)/g
      ))
        names.add(m[1]);
    }
  })(root);
  repoIndex = { root, names, basenames, paths, exts, truncated: bytes > MAX_SCAN_BYTES };
  return repoIndex;
}

// Extensions a reference can plausibly end in. Without this, property accesses
// (`array.length`) and dotted identifiers (`process.env`) read as filenames.
// Every extension the repo itself uses counts too, so a project built on file
// types absent from this baseline still has its references checked.
const REF_EXT = new Set([
  "md", "cs", "ts", "tsx", "js", "mjs", "jsx", "py", "rs", "go", "java", "rb",
  "sh", "ps1", "cmd", "bat", "json", "yml", "yaml", "toml", "xml", "html",
  "css", "sql", "txt", "cfg", "ini", "lock", "png", "jpg", "zip", "mp4", "csv",
]);

// A rule that names a validator, test, or command the repo actually runs should
// be one line pointing at it. The prose restates what the build already enforces.
function checkGuardDuplication(t, prose, root) {
  const idx = indexRepo(root);
  const seen = new Set();
  for (const m of prose.matchAll(/\b([A-Z][A-Za-z0-9]{4,})\b/g)) {
    const name = m[1];
    if (seen.has(name) || !GUARD_NAME.test(name)) continue;
    seen.add(name);
    if (idx.names.has(name))
      report("info", t, "restates-a-guard", `names ${name}, which the repo defines; a pointer may replace the prose`);
  }
  if (idx.truncated) report("info", t, "scan-truncated", "repo scan hit its size cap, guard check is partial");
}

// Anything the file asserts about the filesystem can rot without any edit to the
// file itself, so it is checked against the filesystem rather than trusted.
function checkStaleReferences(t, text, root, selfPath) {
  const idx = indexRepo(root);
  const seen = new Set();
  for (const m of text.matchAll(/`([^`\n]+)`/g)) {
    const ref = m[1].trim().split(/[:\s]/)[0].replace(/[.,;)]$/, "");
    if (seen.has(ref) || ref.length < 3) continue;
    seen.add(ref);
    if (/[*?<>|{}(),$%]/.test(ref) || /^[~.\-]/.test(ref) || /^[a-z]+:\/\//i.test(ref)) continue;

    const ext = (ref.match(/\.([A-Za-z0-9]+)$/) || [])[1];
    const isDir = ref.endsWith("/");
    const known = ext && (REF_EXT.has(ext.toLowerCase()) || idx.exts.has(ext.toLowerCase()));
    if (!isDir && !known) continue;

    // Resolve as written, then as a repo-relative path, then by basename, so a
    // file named without its directory still counts as present.
    if (fs.existsSync(path.resolve(root, ref)) || fs.existsSync(path.resolve(path.dirname(selfPath), ref))) continue;
    if (idx.paths.has(ref) || idx.basenames.has(ref)) continue;
    if ([...idx.paths].some((p) => p.endsWith("/" + ref))) continue;

    report("warn", t, "stale-reference", `\`${ref}\` is named but no such file exists in ${path.basename(root)}`);
  }
}

// A sentence about a state that is gone, such as an old name or what a tool used
// to do, costs every reader and changes nothing they do. Git history keeps it.
function checkSuperseded(t, prose, where = "") {
  const hits = [...prose.matchAll(SUPERSEDED)];
  if (hits.length) report("warn", t, "superseded-state", `${where}${hits.length} references to an earlier state: ${[...new Set(hits.map((x) => x[0].toLowerCase()))].join(", ")}`);
}

function auditClaudeMd(file, root) {
  const t = `claude.md:${file.replace(/\\/g, "/").split("/").slice(-2).join("/")}`;
  const text = fs.readFileSync(file, "utf8");
  const lines = text.split(/\r?\n/);
  const prose = stripCode(text);

  report("stat", t, "size", `${lines.length} lines, ${words(prose)} words`);
  checkSuperseded(t, stripQuoted(prose));

  // Instruction budget: bullets and standalone directive paragraphs.
  const bullets = lines.filter((l) => /^\s*[-*]\s+\S/.test(l)).length;
  const paragraphs = prose.split(/\n\s*\n/).filter((p) => p.trim() && !/^#/.test(p.trim())).length;
  report("stat", t, "instruction-count", `${bullets} bullets, ${paragraphs} non-heading paragraphs`);

  // Where the mass actually is. Choose what to audit from this, not from the
  // section that happens to be top of mind.
  const sections = [];
  let currentSection = { title: "(preamble)", start: 1, lines: [] };
  let inFence = false;
  lines.forEach((l, i) => {
    // A heading inside a fenced block is sample content, not a section of this
    // file. A plan template full of `## Steps` would otherwise split the file
    // into fragments and hide where the mass really is.
    if (/^\s*```/.test(l)) inFence = !inFence;
    if (!inFence && /^##\s+\S/.test(l)) {
      sections.push(currentSection);
      currentSection = { title: l.replace(/^#+\s*/, ""), start: i + 1, lines: [] };
    } else currentSection.lines.push(l);
  });
  sections.push(currentSection);
  const total = words(prose) || 1;
  for (const s of sections) {
    const w = words(stripCode(s.lines.join("\n")));
    if (!w) continue;
    const share = Math.round((w / total) * 100);
    report("stat", t, "section", `${String(w).padStart(5)} words (${String(share).padStart(2)}%)  line ${s.start}  ${s.title}`);
  }

  if (root) {
    checkStaleReferences(t, text, root, file);
    checkGuardDuplication(t, prose, root);
  }

  // Long parentheticals: the specific defect that turns a rule into a case study.
  for (const m of prose.matchAll(/\(([^()]{40,})\)/g)) {
    const w = words(m[1]);
    if (w > LONG_PARENTHETICAL_WORDS) {
      const line = text.slice(0, m.index).split(/\r?\n/).length;
      report("warn", t, "long-parenthetical", `line ${line}: ${w}-word parenthetical: "${m[1].slice(0, 70)}..."`);
    }
  }

  // A date attached to a rule is a claim about when it was last true, which is
  // useful in a file that is explicitly a ledger. It is reported so the rule can
  // be re-checked.
  for (const m of stripQuoted(prose).matchAll(/\(?(confirmed|verified|fixed|added|review(?:ed)?|as of)\s+20\d\d-\d\d(-\d\d)?\)?/gi)) {
    const line = text.slice(0, m.index).split(/\r?\n/).length;
    report("info", t, "dated-provenance", `line ${line}: "${m[0]}", worth re-confirming`);
  }

  // A pointer next to a retelling is the real defect; a pointer alone is the fix.
  for (const l of lines) {
    if (!/^\s*[-*]\s+\S/.test(l)) continue;
    const hasPointer = /`[^`]*\.(md|ts|js|py|cs|json)`|\]\([^)]+\.(md|ts|js|py|cs)\)/.test(l);
    if (hasPointer && words(stripCode(l)) > 45) {
      const line = lines.indexOf(l) + 1;
      report("warn", t, "pointer-with-retelling", `line ${line}: ${words(stripCode(l))}-word bullet that also points at a doc`);
    }
  }

  // Near-duplicate bullets.
  const bulletTexts = lines
    .map((l, i) => ({ i: i + 1, s: stripCode(l).replace(/^\s*[-*]\s+/, "").toLowerCase().replace(/[^a-z0-9 ]/g, " ").replace(/\s+/g, " ").trim() }))
    .filter((b) => /^\s*[-*]\s+\S/.test(lines[b.i - 1]) && words(b.s) >= SHINGLE_SIZE * 2);
  const shingles = bulletTexts.map((b) => {
    const w = b.s.split(" ");
    const set = new Set();
    for (let i = 0; i + SHINGLE_SIZE <= w.length; i++) set.add(w.slice(i, i + SHINGLE_SIZE).join(" "));
    return { ...b, set };
  });
  for (let a = 0; a < shingles.length; a++) {
    for (let b = a + 1; b < shingles.length; b++) {
      const inter = [...shingles[a].set].filter((s) => shingles[b].set.has(s)).length;
      const denom = Math.min(shingles[a].set.size, shingles[b].set.size) || 1;
      if (inter / denom >= NEAR_DUPLICATE_RATIO)
        report("warn", t, "near-duplicate", `lines ${shingles[a].i} and ${shingles[b].i} share ${Math.round((inter / denom) * 100)}% of their phrasing`);
    }
  }

  // Pasted code where a file:line reference would do.
  for (const m of text.matchAll(/```[\s\S]*?```/g)) {
    const n = m[0].split(/\r?\n/).length;
    if (n > 12) {
      const line = text.slice(0, m.index).split(/\r?\n/).length;
      report("info", t, "long-code-block", `line ${line}: ${n}-line code block, consider a file:line reference`);
    }
  }
}

function main() {
  const argv = process.argv.slice(2);
  const mode = argv[0];
  const rest = argv.slice(1);

  const skillRoots = [];
  const claudeFiles = [];
  let skillsRequested = mode === "skills";
  let claudeRequested = mode === "claude";
  let repoRoot = null;
  const takeRoot = (list) => {
    for (let i = list.indexOf("--root"); i !== -1; i = list.indexOf("--root")) {
      const value = list[i + 1];
      if (!value || !value.trim() || value.startsWith("--")) {
        console.error("--root requires a repository path");
        process.exit(2);
      }
      repoRoot = path.resolve(value);
      list.splice(i, 2);
    }
    return list;
  };
  const args = takeRoot([...rest]);
  if (mode === "skills") skillRoots.push(...args);
  else if (mode === "claude") claudeFiles.push(...args);
  else if (mode === "both") {
    let bucket = null;
    for (const a of args) {
      if (a === "--skills") {
        skillsRequested = true;
        bucket = skillRoots;
      } else if (a === "--claude") {
        claudeRequested = true;
        bucket = claudeFiles;
      }
      else if (bucket) bucket.push(a);
      else report("error", "selection", "invalid-target", `${a} comes before --skills or --claude`);
    }
  } else {
    console.error(
      "usage: audit.mjs skills <dir>... | claude <file>... | both --skills <dir>... --claude <file>...\n" +
        "       --root <repo> sets the repository for the stale-reference and guard-duplication checks\n" +
        "                     (default: the folder of each CLAUDE.md file)"
    );
    process.exit(2);
  }

  let skillCount = 0;
  let claudeCount = 0;
  if (!skillsRequested && !claudeRequested)
    report("error", "selection", "no-targets", "select --skills or --claude");

  const audited = new Set();
  for (const root of skillRoots) {
    if (!root.trim() || !fs.existsSync(root) || !fs.statSync(root).isDirectory()) {
      report("error", "skills", "invalid-target", `not a directory: ${root || "(empty path)"}`);
      continue;
    }
    const candidates = fs.existsSync(path.join(root, "SKILL.md"))
      ? [root]
      : fs.readdirSync(root, { withFileTypes: true })
        .filter((e) => e.isDirectory() || e.isSymbolicLink())
        .map((e) => path.join(root, e.name));
    const before = skillCount;
    for (const dir of candidates) {
      const file = path.join(dir, "SKILL.md");
      if (!fs.existsSync(file) || !fs.statSync(file).isFile()) continue;
      // A parent and one of its children name the same skill twice.
      const real = fs.realpathSync(dir);
      if (!audited.has(real)) {
        audited.add(real);
        auditSet.set(real, dir);
      }
      skillCount++;
    }
    if (skillCount === before)
      report("error", "skills", "no-targets", `no SKILL.md targets in directory: ${root}`);
  }
  // Every skill in the run is known before the first is audited, so a file
  // that one skill names inside another reports under its owner in any order.
  for (const real of auditSet.keys()) runRoots.add(path.dirname(real) + path.sep);
  for (const dir of auditSet.values()) auditSkill(dir);
  crossSkillDuplicates();
  for (const file of claudeFiles) {
    if (!file.trim() || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      report("error", "claude", "invalid-target", `not a file: ${file || "(empty path)"}`);
      continue;
    }
    auditClaudeMd(file, repoRoot || path.dirname(path.resolve(file)));
    claudeCount++;
  }
  if (skillsRequested && skillCount === 0)
    report("error", "skills", "no-targets", "requested skills category audited no targets");
  if (claudeRequested && claudeCount === 0)
    report("error", "claude", "no-targets", "requested claude category audited no targets");

  const order = { error: 0, warn: 1, info: 2, stat: 3 };
  findings.sort((a, b) => order[a.level] - order[b.level] || a.target.localeCompare(b.target));
  const counts = { error: 0, warn: 0, info: 0, stat: 0 };
  for (const f of findings) counts[f.level]++;

  let current = null;
  for (const f of findings) {
    if (f.level !== current) {
      current = f.level;
      console.log(`\n== ${current.toUpperCase()} ==`);
    }
    console.log(`${f.target.padEnd(28)} ${f.rule.padEnd(24)} ${f.detail}`);
  }
  console.log(`\nAudited ${audited.size} skill targets and ${claudeCount} CLAUDE.md targets. Checked ${sharedCount} files outside the audited skills.`);
  console.log(`\n${counts.error} errors, ${counts.warn} warnings, ${counts.info} notes`);
  process.exit(counts.error > 0 ? 1 : 0);
}

main();
