# First map with no page: `modfence modules --propose` on mistune with a real model

What the first /modfence starts in the background in a repository with no .mod (6b81ef2). Copy of mistune (working tree
of f7ec702) with .mod and .modfence removed; CLAUDE_BIN = Claude Code 2.1.355, MODFENCE_MODEL=haiku (claude.ai
subscription, no API charge). 2026-12-23.

Result: 26 s; 7 modules saved in .mod/project.mod, the project marked followed (.modfence/on):

| Module | Purpose (model-written, first words) | Paths (first) |
|---|---|---|
| plugin | Adds optional syntax extensions such as tables, footnotes, task lists | src/mistune/plugins/ |
| directive | Handles reStructuredText-style and fenced directives | src/mistune/directives/ |
| parser | Parses Markdown source into block and inline tokens | src/mistune/_inline/, block_parser.py, core.py |
| core | The public Markdown entry point, CLI, table of contents | __init__.py, __main__.py, markdown.py |
| renderer | Turns parsed tokens into HTML, Markdown or reStructuredText | src/mistune/renderers/ |
| tooling | Builds the package, serves or configures the docs | docs/, serve-doc.py, setup.py |
| evaluation | Benchmarks parser speed | benchmark/ |

The grouping is computed (folders, imports, co-change) and one model call sorts and names it (rule 2). Quality was not
scored against a reference here (N/A); the earlier roles evaluation (EVALUATION section 6/7) used ARI against a
doc-built reference.
