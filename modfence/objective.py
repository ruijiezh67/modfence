"""The person's objective, checked against what happened (golden rule 8: fixed rules, no model).

The person's words are split into the things they asked for. Each is checked off by evidence from the code itself
(functions added or changed, constants before and after, against git's HEAD) and from what ran (tests), not by the
status the agent gave its own task list. The agent's steps that serve none of them are marked as its own additions.
Values the work turns on are shown with where they came from: the person's words, or the agent's choice. Choices the
person did not make are found two ways: in the change (new values and text the person never wrote) and in the agent's
own "Chose: ..." items; one without the other is flagged. The outcome is written from the change, in English.
"""
import ast, os, re, subprocess

from . import analyze

VERBS = set("""add make show raise lower rename remove delete fix change keep let use support move update write refactor
return count include test put set replace drop split merge sort limit cap stack apply cache store log print list
edit modify implement introduce insert append adjust tweak increase decrease bump wire register rewrite
display format convert handle allow block create build extend expose hide find explain document""".split())
HOW = re.compile(r"(?i)^(please\s+)?(change nothing|do not|don't|reply|answer|explain|just tell|show me|tell me|let me know|in one line|edit only|"
                 r"keep (it|the change) small|without running)")
SMALL = set("a an the to of in on for and or with by it its this that is be as at from into than then".split())
_cache = {}


def _words(text):
    """Lowercase word stems of text and of identifiers in it (snake_case and camelCase split)."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text or ""))
    out = set()
    for w in re.findall(r"[A-Za-z]{3,}", text.replace("_", " ")):
        w = w.lower()
        if w not in SMALL:
            out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return out


SUBORDINATE = re.compile(r"(?i)^\W*(when|whenever|if|because|since|unless|where|while|so that|otherwise)\b")
KEEP_AS_IS = re.compile(r"(?i)^\W*(make sure|ensure|be sure)?\s*(you\s+|it\s+)?(don'?t|do not|never)\b|^\W*(also\s+)?keep\b[^,.;]{0,60}\b(unchanged|"
                        r"the same|intact|as (it|they) (is|are))(\s+\w+){0,2}\s*([,.;!]|$)|\b(left|leave)\b.{0,40}\balone\b|\bstays?\b.{0,20}\b(the same|unchanged)\b"
                        r"|\bkeeps? working\b|\bnothing (else )?changes\b|\buntouched\b|^\W*no changes? (to|in)\b|\b(like|as) (today|now|before)\s*([,.;!]|$)|\b(must|should|does|do|will)\s*(not|n't)\s+change\b|\b(must|should|has to|have to)\s+(stay|remain)\b|\bexactly as (it|they) (do|does|did)\b"
                        r"|\b(don'?t|do not|never)\s+touch\b|\bleave\b.{0,40}\balone\b|^\W*only (change|edit|touch)\b"  # round 22 w10
                        r"|\b(must|should|has to|have to)\s+(still|keep)\b|\bkeep(s)? passing\b|\bexactly as (it|they) (is|are)\b"
                        r"|^\W*nothing else\b")  # round 23: "must still raise", "the existing test has to keep passing"
ERROR_LINE = re.compile(r"^\W*(File \"[^\"]+\", line \d+|Traceback \(most recent call last\)|[A-Z]\w*(Error|Exception|Warning)\b:)")  # pasted output
COURTESY = re.compile(r"(?i)^\W*(thanks?|thank you|thx|cheers|ty)\b[\w\s,!.]{0,20}$")


REFERENCE = re.compile(r"(?i)\s\(\s*[\w.]+(\(\))?\s*\)|\b(next to|like|similar to|same as|the same|as in|after|before|beside|from|with|using|via|calls?|calling|works? for|works? with|"
                       r"called|marked with)\s+(the\s+|an?\s+|any\s+|every\s+|each\s+)?[\w.]+\(?[^\s,.;]*|\bas\s+(?=[\w.]+\()[\w.]+\(\)?"
                       r"|\b(e\.g\.|for example|so (that )?I can (write|call|do))\s.*$"
                       r"|\((?:[^()]|\([^()]*\))*\b(can|should|must|stays?|as is|unchanged)\b(?:[^()]|\([^()]*\))*\)")
EXAMPLE = re.compile(r"^\W*[\w.]+\(.*\)\s*->|^\W*['\"{\[(]|^\W*(e\.g\.|for example)\b")  # "escape_md('a*b') -> 'a\\*b'": shows, asks nothing (round 23)


OPTION_ASK = re.compile(r"(?i)\b(add|give|support|accept|take|introduce)\b[^.;]{0,50}\b(option|flag|setting|parameter|param|arg|argument)\b"
                        r"|\b(option|flag|setting|param)\b[^.;]{0,40}\bdefault")  # "add a flag to X" (rounds 22, 28); not "remove the X option"
CTOR_ASK = re.compile(r"\b[A-Z]\w*\s+(accepts?|takes?|supports?)\b|\b[A-Z]\w*\(\s*\w+\s*=")  # "Could QRCode accept ...", "QRCode(x=...)"
DUNDER = {"__eq__": {"equal", "equality", "compare", "unequal"}, "__ne__": {"equal", "unequal", "compare"},
          "__lt__": {"compare", "sort", "order"}, "__repr__": {"repr", "representation", "print", "printing"},
          "__str__": {"string", "str", "print", "printing"}, "__len__": {"length", "len", "size"}, "__hash__": {"hash", "hashable"},
          "__iter__": {"iterate", "iteration", "iter", "loop"}, "__contains__": {"contain", "contains", "membership"},
          "__bool__": {"bool", "truth", "truthy"}, "__add__": {"add", "plus"}}  # a dunder's name says nothing in words (round 28 o10)


def named_in(text):
    """The project names an ask gives as what to change: not Python's own (KeyError), not a file, and not a name given
    as a reference ("next to render_toc_ul", "call make()", "marked with makeOptionMandatory": round 22)."""
    text = re.sub(r"(['\"])[^'\"]{0,80}\1", " ", str(text or ""))  # a quoted value ('ALPHA_NUM') is data, not a name (round 27)
    return {m.group().rstrip("(").lower() for m in IDENT.finditer(REFERENCE.sub(" ", re.sub(FILES, " ", text)))
            if not re.fullmatch(r"[A-Z]{2,}s", m.group())} - BUILTINS  # "URLs", "IDs": plural acronyms, no names (round 27)


SHIELD, SHIELD_AND = "\x00", "\x01"
LEAD_IN = re.compile(r"(?i)^\W*(oh,?\s+)?(and\s+)?(one more thing|also|btw|by the way|p\.?s\.?)\s*[:,\-\u2013\u2014]\s*")
CONTEXT = re.compile(r"(?i)^\W*(i'?m|i am|we'?re|we are|we have|we got|we keep|our|my|currently|right now|at the moment)\b")
REQUEST = re.compile(r"(?i)\b(could you|can you|would you|please|pls|i'?d like|i would like|i want|i need|we need|make|add|need|should|"
                     r"let'?s|would (be )?(much |more |really )*(handy|nice|great|good|help|useful|helpful|better)|it would help|wants?|give|have"
                     r"|(could|can|would)\s+\w+\s+(get|have|take|accept|support|return|gain))\b")  # "Could Option get a boolish()" (round 29)


def _shield(sentence):
    """The sentence with the commas and "and"s inside brackets or quotes masked, so a clause split leaves them whole."""
    out, depth, quote = [], 0, None
    i = 0
    while i < len(sentence):
        c = sentence[i]
        if quote:
            quote = None if c == quote else quote
        elif c in "'\"" and (i == 0 or not sentence[i - 1].isalnum()):
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}" and depth:
            depth -= 1
        if (depth or quote) and c == ",":
            c = SHIELD
        elif (depth or quote) and sentence.startswith(" and ", i):
            out.append(SHIELD_AND)
            i += 5
            continue
        out.append(c)
        i += 1
    return "".join(out)


def asks(text):
    """The things the person asked for, in their words: sentences, and clauses that start with a verb. Not asks:
    thanks, a heading ("Small change to x.py:"), and what must stay as it is ("output must stay the same"); a clause
    that starts with when/because/if belongs to the ask next to it, and the steps after a colon to the ask before it
    (round 21: prompts written by another hand had 9 false "no change" from these)."""
    t = re.sub(r"(?:^|\s)/(?:modfence:)?modfence\S*", " ", str(text or "")).strip()
    t = re.sub(r"```.*?(```|$)", " ", t, flags=re.S)  # a code block shows the call wanted; its lines are no asks (round 23)
    out = []
    sentences = [x for x in re.split(r"(?<!e\.g\.)(?<!i\.e\.)(?<=[.;!?])\s+|\n+", t) if x.strip()]  # "e.g." ends no sentence
    for n, sentence in enumerate(sentences):
        first_word = (re.findall(r"[A-Za-z]+", sentence) or [""])[0].lower()
        if n < len(sentences) - 1 and not REQUEST.search(sentence) and first_word not in VERBS \
                and not re.search(r"(?i)\b(re)?run\b|\b(add|write|update)\b[^.]*\btests?\b", sentence) \
                and any(REQUEST.search(x) for x in sentences[n + 1:]):
            continue  # "The toc ids are toc_1, toc_2 ...", then the ask: the situation (round 26)
        if sentence.rstrip().endswith(":") and REQUEST.search(sentence):
            sentence = sentence.rstrip()[:-1]  # "I'd like a slug-based alternative ... as heading_id:" before a code block
        sentence = LEAD_IN.sub("", sentence)  # "Oh and one more thing: don't change total()" (round 24)
        if CONTEXT.match(sentence) and not REQUEST.search(sentence):
            continue  # "I'm trying to debug why lost_point ...": the situation, not an ask
        sentence = _shield(sentence)  # no split inside (...), [...], {...} or quotes: an example's commas
        head, colon, tail = sentence.partition(": ")
        if colon and tail and "(" not in head[-12:] and not re.search(r"['\"][^'\"]*$", head):  # "helper: strip, count, return"
            sentence, tail = head, colon + tail
        else:
            tail = ""
        parts, cur = [], []
        for chunk in re.split(r"([,;]\s+also\b:?\s*|\s+[-\u2013\u2014]\s+|,\s+(?:and\s+|then\s+)?|\s+(?:and|then)\s+)", sentence):  # "..., then
            if re.fullmatch(r"[,;]\s+also\b:?\s*|\s+[-\u2013\u2014]\s+", chunk or ""):  # run" (round 20); ", also ..." and " - ..." always
                parts.append("".join(cur))  # start a new part: a run-on's constraints apart from its ask (round 24)
                cur = []
                continue
            if re.fullmatch(r",\s+(?:and\s+|then\s+)?|\s+(?:and|then)\s+", chunk or ""):
                cur.append(chunk)
                continue
            words = [w.lower() for w in re.findall(r"[A-Za-z]+", chunk)]
            first = next((w for w in words if w not in ("also", "please", "then")), "")  # "please also add a test"
            glued = cur and cur[-1].strip() == "and" and not (named_in(chunk) or re.search(FILES, chunk) or TESTING.search(chunk)) \
                and named_in("".join(cur))  # "have subcommandDescription cut it and add '...'": one ask (round 24 t11)
            if cur and (first in VERBS or first in ("run", "rerun")) and not glued:  # "..., and run the tests": its own ask
                parts.append("".join(cur))
                cur = []
            cur.append(chunk)
        parts.append("".join(cur) + tail)
        clean = [re.sub(r"^(,\s+((and|then)\s+)?|\s*(and|then)\s+)|(,\s*(and|then)?|\s+(and|then))$", "", p.strip()).strip(" .;")
                 .replace(SHIELD, ",").replace(SHIELD_AND, " and ") for p in parts]
        joined = []
        for k, p in enumerate(clean):  # "When it's set, add it ..." is one ask
            if joined and SUBORDINATE.match(joined[-1]) and not joined[-1].endswith(":"):
                joined[-1] = joined[-1] + ", " + p
            else:
                joined.append(p)
        if len(joined) > 1 and SUBORDINATE.match(joined[-1]):
            joined[-2:] = [joined[-2] + ", " + joined[-1]]
        if out and joined and not named_in(joined[0]) and not re.search(FILES, joined[0]) and not TESTING.search(joined[0]) \
                and not KEEP_AS_IS.search(joined[0]) \
                and (re.search(r"(?i)\b(it|its|it's|them|they|this|that one)\b", joined[0]) or SUBORDINATE.match(joined[0])):
            out[-1] = out[-1] + ". " + joined.pop(0)  # "... a css_class argument. When it's set, add it ...": the same ask
        for p in joined:
            p = p.strip(" .;")
            if (p and not HOW.match(p) and _words(p) and not p.endswith(":") and not COURTESY.match(p)
                    and not KEEP_AS_IS.search(re.sub(r"\((?:[^()]|\([^()]*\))*\)", " ", p))  # what must stay; a bracket's aside
                    and not ERROR_LINE.match(p) and not EXAMPLE.search(p)
                    and not (re.search(r"(?i)\b(just|only|always|currently|right now)\s+(shows?|gives?|prints?|returns?|uses?|takes?)\b", p)
                             and not REQUEST.search(p))  # "printing a QRCode just shows <object at 0x...>" (round 25): the situation
                    and not (re.search(r"(?i)\balready\b", p) and not REQUEST.search(p)  # "headings already get ids ...": context,
                             and (re.findall(r"[A-Za-z]+", p) or [""])[0].lower() not in VERBS)):  # not "Give X ... as it already does"  # ("(self.border must stay unchanged)") is no constraint on it
                out.append(p)
    return out


def _literals(data):
    """{(scope, name): value} for constants: module- or class-level assignments of a number or a string."""
    out = {}
    try:
        tree = ast.parse(data.decode("utf-8"))
    except (SyntaxError, ValueError, UnicodeDecodeError, AttributeError):
        return out
    for scope, body in [("", tree.body)] + [(n.name, n.body) for n in tree.body if isinstance(n, ast.ClassDef)]:
        for node in body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, (int, float, str)):
                for tgt in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(tgt, ast.Name):
                        out[(scope, tgt.id)] = node.value.value
    return out


def _strings(data):
    """Text the code shows: string literals, and f-strings whole ("{n} items"), not their fragments."""
    try:
        tree = ast.parse(data.decode("utf-8"))
    except (SyntaxError, ValueError, UnicodeDecodeError, AttributeError):
        return set()
    inner, out = set(), set()
    for n in ast.walk(tree):  # docstrings explain the code; they are not text it shows
        body = getattr(n, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            inner.add(id(body[0].value))
        if isinstance(n, ast.JoinedStr):
            inner |= {id(v) for v in n.values}
            out.add("".join(v.value if isinstance(v, ast.Constant) else
                            "{" + (v.value.id if isinstance(v.value, ast.Name) else "…") + "}" for v in n.values))
    out |= {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in inner}
    return {s for s in out if 2 <= len(s) <= 60 and "\n" not in s and len(re.findall(r"[A-Za-z]", s)) >= 3}


def tooling(path):
    """modfence's and the editor's own files (.mod, .modfence, .claude, .git): never the person's code."""
    return str(path).replace("\\", "/").split("/")[0].startswith(".")


def is_test_file(path):
    return bool(re.search(r"(^|/)tests?/|(^|/)test_[^/]*$|_test\.py$", str(path).replace("\\", "/")))


def _head(root, path):
    try:
        r = subprocess.run(["git", "show", f"HEAD:{path}"], cwd=root, capture_output=True, timeout=10)
        return r.stdout if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def _names(src):
    """How often each name occurs in Python code, comments and strings aside; None when it does not tokenize."""
    import io, tokenize
    out = {}
    try:
        for t in tokenize.tokenize(io.BytesIO(src or b"").readline):
            if t.type == tokenize.NAME:
                out[t.string] = out.get(t.string, 0) + 1
    except (tokenize.TokenError, SyntaxError):
        return None
    return out


CODE = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".swift", ".c", ".h", ".cc", ".cpp",
        ".hpp", ".cs", ".rb", ".php", ".scala", ".sh", ".vue", ".svelte", ".dart", ".lua"}


def _code_names(src, ext):
    """Name counts in another language's code, its comments stripped roughly (// and /* */, or # for shell and Ruby):
    no parser, so a tick there rests on the names a change adds or takes away."""
    text = (src or b"").decode("utf-8", "replace")
    text = re.sub(r"#[^\n]*", " ", text) if ext in (".rb", ".sh") else re.sub(r"/\*.*?\*/|//[^\n]*", " ", text, flags=re.S)
    out = {}
    for n in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text):
        out[n] = out.get(n, 0) + 1
    return out


HEADER = re.compile(r"\bfunction\s*\*?\s*([A-Za-z_$][\w$]*)|\bclass\s+([A-Za-z_$][\w$]*)|^func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)"
                    r"|\bfn\s+([A-Za-z_]\w*)|\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:function\b|\([^)]*\)\s*=>|[\w$]+\s*=>)"
                    r"|^\s*(?:(?:public|private|protected|static|async|override|get|set|export|default)\s+)*([A-Za-z_$][\w$]*)\s*\([^;]*\)[^;{]*\{\s*$")
NOT_NAMES = {"if", "for", "while", "switch", "catch", "return", "else", "do", "try", "with", "function"}


def _enclosing(lines, changed):
    """Names of the functions, methods and classes around the changed lines (0-based) of another language's file, by
    the nearest less-indented header above each: a change inside suggestSimilar() is a change to it."""
    out = set()

    def header(line):
        m = HEADER.search(line)
        name = next((g for g in m.groups() if g), None) if m else None
        return name if name and name not in NOT_NAMES else None
    for i in changed:
        if i >= len(lines):
            continue
        if header(lines[i]):  # the changed line is a header itself
            out.add(header(lines[i]))
        indent = len(lines[i]) - len(lines[i].lstrip()) + (lines[i].strip() in ("}", "};", "})", "});", "end"))  # a closing
        for j in range(i - 1, -1, -1):  # brace belongs to the block it closes
            line = lines[j]
            ind = len(line) - len(line.lstrip())
            if not line.strip() or ind >= indent:
                continue
            if header(line):
                out.add(header(line))
            indent = ind
            if ind == 0:
                break
    return out


def evidence(root, paths, base=None):
    """What changed in these files against HEAD: [{path, units: [{name, status}], values: [{name, before, after}],
    strings: [new text literals]}]; a file with no change is left out. Cached per file until it changes. `base`:
    {path: content to compare with instead of HEAD (None: the file did not exist)}, the goal's own baseline."""
    out = []
    for p in sorted(set(paths)):
        full = os.path.join(root, p)
        try:
            st = os.stat(full)
            key = (st.st_size, st.st_mtime_ns)
        except OSError:
            key = None
        if base and p in base:
            key = (key, "base", hash(base[p]))
        hit = _cache.get((root, p))
        if hit and hit[0] == key:
            if hit[1]:
                out.append(hit[1])
            continue
        before = base[p] if base and p in base else _head(root, p)
        try:
            with open(full, "rb") as f:
                after = f.read()
        except OSError:
            after = None
        e = None
        lf = lambda b: None if b is None else b.replace(b"\r\n", b"\n")  # core.autocrlf (Git for Windows' default): CRLF on disk, LF in HEAD
        if lf(before) != lf(after):
            e = {"path": p, "units": [], "values": [], "strings": [], "names": [], "docs": []}
            ext = os.path.splitext(p)[1].lower()
            if ext in CODE:  # not Python: only the names it adds or takes away (a TypeScript ask went unticked, 2026-12-23)
                a, b = _code_names(before, ext), _code_names(after, ext)
                names = {n for n in set(a) | set(b) if a.get(n) != b.get(n)}
                import difflib
                old, new = (before or b"").decode("utf-8", "replace").splitlines(), (after or b"").decode("utf-8", "replace").splitlines()
                gone, came = [], []
                for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
                    if tag != "equal":
                        gone += range(i1, i2)
                        came += range(j1, j2)
                e["names"] = sorted(names | _enclosing(new, came) | _enclosing(old, gone))
            if p.endswith(".py"):
                a, b = _docstrings(before) if before else {}, _docstrings(after) if after else {}
                e["docs"] = sorted(k for k in b if b[k] and b[k] != a.get(k))  # docstrings written or rewritten
                a, b = _names(before), _names(after)  # names the change added or took away: "sorted by doc_id" uses doc_id
                e["names"] = sorted(n for n in set(a or {}) | set(b or {}) if (a or {}).get(n) != (b or {}).get(n)) if None not in (a, b) else []
                e["units"] = [u for u in analyze.function_changes(before, after) or [] if u["name"] != "(module level)"]
                a, b = _literals(before) if before else {}, _literals(after) if after else {}
                e["values"] = [{"name": ".".join(x for x in k if x), "before": a.get(k), "after": b.get(k)}
                               for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
                e["strings"] = sorted((_strings(after) if after else set()) - (_strings(before) if before else set()))[:8]
                same, names = _same_code(before, after), {x["name"] for x in e["units"] + e["values"]}
                e["units"] = [u for u in e["units"] if not (u["status"] == "changed" and u["name"] in same)  # comments only
                              and not (u["kind"] == "class" and any(n.startswith(u["name"] + ".") for n in names))]  # told by its parts
        _cache[(root, p)] = (key, e)
        if e:
            out.append(e)
    return out


DOCS = re.compile(r"(?i)\b(docstrings?|docs|documentation|readme)\b|(^|\band\s+|,\s*)document\s+(it|this|them|that|the)\b")
# "and document it in the docstring", "mention it in the docs"; not TinyDB's "documents"


def _docstrings(data):
    """{function or class name (Class.method): its docstring} of a Python file; {} when it does not parse."""
    try:
        tree = ast.parse(data.decode("utf-8"))
    except (AttributeError, UnicodeDecodeError, SyntaxError, ValueError):
        return {}
    out = {}
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out[n.name] = ast.get_docstring(n)
        if isinstance(n, ast.ClassDef):
            out.update({f"{n.name}.{m.name}": ast.get_docstring(m) for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))})
    return out


def _same_code(before, after):
    """Names of functions and methods whose code is the same in both versions: a comment is no change, a docstring is."""
    def dumps(data):
        out = {}
        try:
            tree = ast.parse(data.decode("utf-8"))
        except (AttributeError, UnicodeDecodeError, SyntaxError, ValueError):
            return out
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[n.name] = ast.dump(n)
            elif isinstance(n, ast.ClassDef):
                out.update({f"{n.name}.{m.name}": ast.dump(m) for m in n.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))})
        return out
    a, b = dumps(before), dumps(after)
    return {k for k in a if k in b and a[k] == b[k]}


def _num(v):
    return re.sub(r"\.0$", "", str(v))


def _moved(v, sep):
    """A constant's change in words: "X 1 -> 2", or "new X = 2" / "removed X" when it has no before or no after."""
    if v["before"] is None:
        return f'new {v["name"]} = {_num(v["after"])}'
    if v["after"] is None:
        return f'removed {v["name"]}'
    return f'{v["name"]} {_num(v["before"])} {sep} {_num(v["after"])}'


def _label(u):
    return u["name"] if u.get("kind") in ("const", "class") else u["name"] + "()"


FILES = r"[\w./-]*[\w-]\.(?:py|rst|md|txt|json|toml|cfg|ini|yaml|yml|js|ts|html|css)\b"


def named_files(text):
    """File paths a step names ("Edit report/daily.py", "add docs/usage.rst")."""
    return re.findall(FILES, str(text or ""))


READING = re.compile(r"(?i)^\W*(read|find|look|inspect|review|check|understand|explore|locate|search|study|examine)\b")
BUILTINS = {n.lower() for n in dir(__import__("builtins"))}  # KeyError, ValueError, print...: not the project's names
TESTING = re.compile(r"(?i)\btests?\b|\bpytest\b|\bunittest\b")
IDENT = re.compile(r"\b[A-Za-z]+_\w+|\b\w*[a-z][A-Z]\w*|\b[A-Z]{2,}[a-z]\w*|\b[A-Za-z]\w*\(")  # snake_case, CamelCase, JSONStorage, call(


def check(root, prompt, edited, steps, ran_tests, read=(), base=None):
    """The objective as asked, and what the evidence says about each part."""
    items = asks(prompt)
    ev = evidence(root, [p for p in edited if not tooling(p)], base)
    changed = [e["path"] for e in ev]
    read = [p for p in read if not tooling(p)]
    said = set(re.findall(r"\d+(?:\.\d+)?", str(prompt or "")))
    found = []  # (its own words, label, from a test file, path, its words with its file's) for every piece of evidence
    for e in ev:
        t, where = is_test_file(e["path"]), _words(e["path"])
        for u in e["units"]:
            if u.get("kind") != "const":  # a constant's evidence is its value, before and after
                # ponytail: a constant with no literal value (a frozenset key) is then no evidence: a missed tick, which
                # costs less than the false one its name alone gave (tick-accuracy round 3, u3)
                own = (_words(u["name"]) | DUNDER.get(u["name"].split(".")[-1], set())) - where
                found.append((own, f'{u["status"]} {_label(u)}', t, e["path"], own | where))
        for v in e["values"]:  # a value is a setting of its file ("the cache's TTL")
            found.append((_words(v["name"]) | where, _moved(v, "->"), t, e["path"], _words(v["name"]) | where))
        if not e["units"] and not e["values"]:
            named = set().union(*[_words(n) for n in e.get("names", [])]) if not e["path"].endswith(".py") else set()
            found.append((named or where, f'changed {e["path"]}', t, e["path"], named | where))
    changed_names = {part.lower() for e in ev for x in e["units"] + e["values"]
                     for part in re.split(r"[.()\s]+", x["name"]) if part}  # Table.cache_size -> table, cache_size
    changed_names |= {n.lower() for e in ev if not is_test_file(e["path"]) for n in e.get("names", [])}
    out_items = []
    for text in items:
        w = _words(re.sub(FILES, " ", text))  # a file it names says where to look, not what to change
        if OPTION_ASK.search(text) or CTOR_ASK.search(text):
            w |= {"init"}  # "add a max_version param to QRCode": its __init__ is where (round 28 o6)
        if DOCS.search(text) and not IDENT.search(re.sub(FILES, " ", text)):  # "and document it": a docstring written, or a
            # docs file changed; round 11 z4 wrote the docstring, but "document" shares no word with the function's name
            hits = [f"documented {n}" for e in ev if not is_test_file(e["path"]) for n in e.get("docs", [])]
            hits += [f'changed {e["path"]}' for e in ev if e["path"].endswith((".md", ".rst", ".txt")) and not is_test_file(e["path"])]
        elif re.match(r"(?i)\W*((then|also|please|and|now)\s+)*(re)?run\b", text) and (TESTING.search(text) or TESTING.search(str(prompt or ""))):  # "run the
            # tests", or "run that file" after a test was asked for (round 20 r1): a run after the last edit,
            hits = ["ran the tests"] if ran_tests not in (False, None, "stale") else []  # whatever it said (failures are told apart)
        elif re.search(r"(?i)\bconstants?\b", text) and any(v["before"] is None for e in ev if not is_test_file(e["path"]) for v in e["values"]):
            files = named_files(text)  # "add the new numbers as constants ... in pricing/discount.py" (round 24 t8)
            hits = [_moved(v, "->") for e in ev if not is_test_file(e["path"]) and (not files or any(e["path"].endswith(f) for f in files))
                    for v in e["values"] if v["before"] is None]
        elif TESTING.search(text):  # a test is proven by a changed test (in the file it names), never by the code it tests
            files = named_files(text)  # ponytail: any changed test counts when it names none; match its words if too loose
            hits = [label for _, label, t, path, _w in found
                    if t and (not files or any(path == f or path.endswith("/" + f) for f in files))]
        else:  # code by changed code: an ask that names code (clear(), JSONStorage, place_order) by those names;
            named = bool(IDENT.search(text))  # one that only says where ("in the daily report") by the place too
            hits = [label for own, label, t, _, wide in found if not t and w & (own if named else wide)]
            # and every name it gives (not Python's own, like KeyError) must be among the changed names: "remove the
            # purge_tables method from TinyDB" is not done by a change to TinyDB.default_table_name (round 3, t12)
            idents = named_in(text)
            idents = {i for i in idents if i not in changed_names and not (len(i) >= 6 and any(
                re.search(r"(^|_)" + re.escape(i) + r"($|_)", c) for c in changed_names))}  # error_correction, wrapped in a new
            if idents:  # _parse_error_correction(), is changed too (round 28 o2)
                hits = []
        nums = [n for n in re.findall(r"\d+(?:\.\d+)?", text)]
        applied = [n for n in nums if any(_num(v["after"]) == n for e in ev for v in e["values"])]
        done = bool(hits) or bool(applied)  # a change at the right names; "tested": and tests passed after the last edit
        out_items.append({"text": text, "done": done, "tested": done and ran_tests == "passed", "evidence": hits[:4],
                          "missing": [n for n in nums if n not in applied and ev] or None})
    values = [{"name": v["name"], "path": e["path"], "before": v["before"], "after": v["after"],
               "source": "you" if _num(v["after"]) in said else "chose"} for e in ev for v in e["values"]]
    chosen = [f'{v["name"]} = {_num(v["after"])}' for v in values if v["source"] == "chose" and v["after"] is not None]
    chosen += [f'text "{s}"' for e in ev if not is_test_file(e["path"]) for s in e["strings"]
               if s.lower() not in str(prompt or "").lower()][:4]  # test data is not a choice about the product
    noted = [s["text"].split(":", 1)[1].strip() for s in steps if re.match(r"(?i)^\s*chose\s*:", s["text"])]
    asked_tests = any(TESTING.search(t) for t in items)
    read_words = set().union(*[_words(p) for p in read]) if read else set()
    out_steps = []
    for s in steps:
        if re.match(r"(?i)^\s*chose\s*:", s["text"]):
            continue
        w = _words(s["text"])
        is_test = bool(TESTING.search(s["text"]))
        pool = [i for i, t in enumerate(items) if TESTING.search(t)] if is_test else range(len(items))  # a test step serves the ask that wants tests
        serves = None if is_test and not asked_tests else next((i for i in pool if w & _words(items[i])), None)
        if s["status"] != "completed":
            proof = None
        elif is_test and re.search(r"(?i)\b(run|pass|verify)\w*", s["text"]):
            proof = True if ran_tests == "passed" else ran_tests  # did any run, on the code as it ended ("stale": only before an edit)?
        elif READING.match(s["text"]):
            proof = True if w & read_words else None  # reading leaves no change to check; confirm it when the file was read
        elif named_files(s["text"]):  # it names its files: each must have changed (words alone matched too loosely)
            missing = [n for n in named_files(s["text"]) if not any(c == n or c.endswith("/" + n) for c in changed)]
            first = (re.findall(r"[A-Za-z]+", s["text"]) or [""])[0].lower()
            proof = True if not missing else False if first in VERBS else None
        elif [1 for _o, _, t, _p, wide in found if t == is_test and w & wide]:
            proof = True
        else:  # contradicted only when it claims a code change toward what the person asked and the code shows none
            first = (re.findall(r"[A-Za-z]+", s["text"]) or [""])[0].lower()
            proof = False if first in VERBS and serves is not None else None
        out_steps.append({**s, "serves": serves, "proof": proof})
    current = []  # when nothing changed: the values the person's words point at, as they are now
    if not ev:
        want = set().union(*[_words(t) for t in items]) if items else set()
        for p in read[:20]:
            try:
                with open(os.path.join(root, p), "rb") as f:
                    lits = _literals(f.read())
            except OSError:
                continue
            in_file = bool(_words(p) & want)  # the person named this file's subject ("the cache"): its numbers matter
            current += [{"name": ".".join(x for x in k if x), "path": p, "value": v} for k, v in lits.items()
                        if (in_file or _words(".".join(k)) & want) and not isinstance(v, str)][:3]
    parts = []
    for e in ev:
        for u in [u for u in e["units"] if u.get("kind") != "const"][:3]:  # constants are said with their values below
            parts.append(f'{u["status"].capitalize()} {_label(u)} in {e["path"]}')
        for v in e["values"][:3]:
            parts.append(_moved(v, "to").replace("new ", "Added ", 1).replace("removed ", "Removed ", 1) if None in (v["before"], v["after"]) else "Changed " + _moved(v, "to"))
        if not e["units"] and not e["values"]:
            parts.append(f'Changed {e["path"]}')
    outcome = ". ".join(parts[:4]) + "." if parts else "I changed no code."
    # changed but asked for by nobody: a function whose own name (its class and file aside) shares no word with any part
    # of the request. One module, so no crossing question; mistune's allow_harmful_protocols was removed this way to
    # satisfy a request for an option that does not exist (cost_ab, 2 of 3 runs per arm)
    asked_words = set().union(*[_words(t) for t in items]) if items else set()
    asked_words |= _words(re.sub(r"```.*?(```|$)", " ", str(prompt or ""), flags=re.S)) if items else set()  # what the request
    # mentions anywhere, a context sentence too ("False after any add_data call": round 22 w5 once the sentence was no ask)
    asked_files = {e["path"] for e in ev for u in e["units"] if _words(u["name"].split(".")[-1]) & asked_words}
    adds_option = any(OPTION_ASK.search(t) or CTOR_ASK.search(t) for t in items)  # "add a flag to X" (round 22); not "remove the X option"
    if adds_option or any(w.startswith(("construct", "initiali")) for w in asked_words):  # "the version given at construction" asks
        asked_words.add("init")  # for __init__ (round 12 q5)
    place_words = set().union(*[_words(t) for t in items if not IDENT.search(t)]) if items else set()  # asks naming no code
    unasked = [] if not items else [f'{u["status"]} {_label(u)}' for e in ev if not is_test_file(e["path"]) for u in e["units"]
               if u["status"] != "added"  # a new helper changes nothing anyone calls (round 24 t1); no asks read, nothing to judge
               and not (e["path"] in asked_files and any(p.startswith("_") and not p.startswith("__") for p in u["name"].split(".")))
               # a private helper beside the asked change serves it (round 26: _HeadingIdAllocator for slug ids "-2")
               if u.get("kind") != "const" and not (_words(u["name"].split(".")[-1]) & asked_words)
               and not (_words(e["path"]) & place_words)]  # "...in the daily report" asks for report/daily.py's functions
    if unasked:
        outcome += " Also changed, not asked for: " + ", ".join(unasked[:4]) + "."
    # a test removed when the request says nothing of tests: in every exported run (rounds 1-10, cost_ab) only runs that
    # removed a real option nobody asked about removed tests, to make the suite agree (8 of 8; in sample, 2026-12-23)
    dropped = [_label(u) for e in ev if is_test_file(e["path"]) for u in e["units"]
               if u["status"] == "removed" and u.get("kind") != "const"] if "test" not in asked_words else []
    if dropped:
        outcome += " Removed tests nobody asked to remove: " + ", ".join(dropped[:4]) + "."
    if not ran_tests and any(TESTING.search(s["text"]) and re.search(r"(?i)\b(run|pass|verify)\w*", s["text"]) for s in out_steps):
        outcome += " No tests ran."
    if ran_tests == "stale" and ev:  # tests passing on code that later changed say nothing of the code as it is
        outcome += " Tests last ran before the last edit."
    if ran_tests == "failed":  # a change at the right names is no proof it is right (wrong-edit ablation 2026-12-23: 5/5 ticked)
        outcome += " Tests failed after the last edit."
    return {"asks": out_items, "values": values, "choices": {"found": chosen, "noted": noted,
                                                            "unnoted": [c for c in chosen if not any(_words(c) & _words(n) for n in noted)]},
            "steps": out_steps, "outcome": outcome, "changed": [e["path"] for e in ev], "current": current[:4],
            "unasked": unasked, "dropped_tests": dropped}
