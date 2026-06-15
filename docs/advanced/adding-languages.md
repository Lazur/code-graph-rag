---
description: "Add support for new programming languages to Code-Graph-RAG using Tree-sitter grammars."
---

# Adding Languages

Code-Graph-RAG makes it easy to add support for any language that has a Tree-sitter grammar. The system automatically handles grammar compilation and integration.

!!! warning
    While you can add languages yourself, we recommend waiting for official full support to ensure optimal parsing quality, comprehensive feature coverage, and robust integration. [Submit a language request](https://github.com/vitali87/code-graph-rag/issues) if you need a specific language supported.

## Quick Start

Use the built-in language management tool:

```bash
cgr language add-grammar <language-name>
```

Examples:

```bash
cgr language add-grammar c-sharp
cgr language add-grammar php
cgr language add-grammar ruby
cgr language add-grammar kotlin
```

## Custom Grammar Repositories

For languages hosted outside the standard tree-sitter organization:

```bash
cgr language add-grammar --grammar-url https://github.com/custom/tree-sitter-mylang
```

## What Happens Automatically

When you add a language, the tool automatically:

1. **Downloads the Grammar**: Clones the tree-sitter grammar repository as a git submodule
2. **Detects Configuration**: Auto-extracts language metadata from `tree-sitter.json`
3. **Analyzes Node Types**: Automatically identifies AST node types for functions/methods, classes/structs, modules/files, and function calls
4. **Compiles Bindings**: Builds Python bindings from the grammar source
5. **Updates Configuration**: Adds the language to `codebase_rag/language_spec.py`
6. **Enables Parsing**: Makes the language immediately available for codebase analysis

## Example: Adding C# Support

```bash
$ cgr language add-grammar c-sharp
Using default tree-sitter URL: https://github.com/tree-sitter/tree-sitter-c-sharp
Adding submodule from https://github.com/tree-sitter/tree-sitter-c-sharp...
Successfully added submodule at grammars/tree-sitter-c-sharp
Auto-detected language: c-sharp
Auto-detected file extensions: ['cs']
Auto-detected node types:
Functions: ['destructor_declaration', 'method_declaration', 'constructor_declaration']
Classes: ['struct_declaration', 'enum_declaration', 'interface_declaration', 'class_declaration']
Modules: ['compilation_unit', 'file_scoped_namespace_declaration', 'namespace_declaration']
Calls: ['invocation_expression']

Language 'c-sharp' has been added to the configuration!
Updated codebase_rag/language_spec.py
```

## Managing Languages

```bash
cgr language list-languages

cgr language remove-language <language-name>
```

## Language Configuration

Each language is an entry in the `LANGUAGE_SPECS` dict in `codebase_rag/language_spec.py`, built from the `LanguageSpec` dataclass. The tool appends an entry like this:

```python
"language-name": LanguageSpec(
    language="language-name",
    file_extensions=(".ext1", ".ext2"),
    function_node_types=("function_declaration", "method_declaration"),
    class_node_types=("class_declaration", "struct_declaration"),
    module_node_types=("compilation_unit", "source_file"),
    call_node_types=("call_expression", "method_invocation"),
),
```

!!! note
    Values are **tuples**, not lists, and the first field is `language=` (not `name=`). The built-in languages keep their node-type tuples as named constants in `codebase_rag/constants.py` (e.g. `SPEC_PHP_FUNCTION_TYPES`) and reference them in the spec; the auto-generated entry above inlines the tuples instead. Both forms are equivalent — feel free to refactor a generated entry to use constants.

`LanguageSpec` also accepts optional fields you may need to set by hand for richer parsing:

- `import_node_types` / `import_from_node_types` — node types for import statements
- `package_indicators` — files that mark a package root (e.g. `("__init__.py",)`)
- `name_field` / `body_field` — the AST field names for a node's name and body (default `"name"` / `"body"`)
- `function_query` / `class_query` / `call_query` — raw Tree-sitter queries that override the node-type lists when a simple type match isn't enough

## Troubleshooting

**Grammar not found**: Use a custom URL if the automatic URL doesn't work:

```bash
cgr language add-grammar --grammar-url https://github.com/custom/tree-sitter-mylang
```

**Version incompatibility**: If you get "Incompatible Language version" errors:

```bash
uv add tree-sitter@latest
```

**Missing node types**: The tool automatically detects common node patterns, but you can manually adjust the configuration in `language_spec.py` if needed.

**Class methods not extracted (no `Method` nodes / `DEFINES_METHOD` edges)**: Class methods are discovered through `function_node_types` — there is no separate "method" field. The parser captures every `function_node_types` match and promotes it to a `Method` when it sits inside a `class_node_types` node. So the method node type must be listed in `function_node_types`. Check the grammar's `node-types.json` for the right name (it is often distinct from a plain function — e.g. PHP uses `method_declaration` inside `class_declaration` → `declaration_list`, while a top-level function is `function_definition`). If methods are missing, add that method node type to `function_node_types`.
