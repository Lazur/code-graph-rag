---
description: "Agent-facing guide for writing correct, efficient Cypher against the code knowledge graph on Memgraph — schema, dialect rules, validated recipes, and common-mistake fixes."
---

# Cypher Query Guide

This page is the cheat-sheet for querying the code knowledge graph **without errors**.
The graph is stored in **Memgraph** (queried through `pymgclient`), so the Cypher dialect
differs from Neo4j 5 in important ways. Natural-language questions are translated to Cypher
by the [Cypher Generator](../sdk/cypher-generator.md); these rules keep that translation —
and any hand-written Cypher — valid and fast.

!!! tip "Two-line summary"
    1. **Only the labels and edges in [the schema](../architecture/graph-schema.md) exist.** Anything else is a hallucination.
    2. **Memgraph has no `COUNT{}`/`COLLECT{}`/`EXISTS{}` subqueries and no pattern comprehensions.** Count with `WITH x, count(...)`, and filter existence with `WHERE (a)-[:R]->(b)`.

---

## 1. Source of truth: the schema

The canonical label and relationship list lives in
[Graph Schema](../architecture/graph-schema.md). Treat it as a closed world — if a label or
edge is not listed there, **it does not exist** and the query will fail or return nothing.

### Node labels

15 labels are defined; which ones are populated depends on the language and repo. Every
code node also carries `absolute_path`, `start_line`, `end_line`, and (except `Method`)
`is_exported`, in addition to the properties below.

| Label | Key properties | Notes |
|-------|----------------|-------|
| `Project` | `name` | Single root node. |
| `Package` | `qualified_name`, `name`, `path` | Language-dependent; may be absent. |
| `Folder` | `path`, `name`, `absolute_path` | Directory. |
| `File` | `path`, `name`, `extension` | Source file. |
| `Module` | `qualified_name`, `name`, `path` | Importable unit; **filter folders/modules by `path`**. |
| `Class` | `qualified_name`, `name`, `decorators` | |
| `Function` | `qualified_name`, `name`, `decorators` | Module-level. |
| `Method` | `qualified_name`, `name`, `decorators` | Belongs to a `Class`. |
| `Interface` | `qualified_name`, `name` | |
| `Enum` | `qualified_name`, `name` | |
| `Type` | `qualified_name`, `name` | |
| `Union` | `qualified_name`, `name` | Language-dependent; may be absent. |
| `ModuleInterface` | `qualified_name`, `name`, `path` | Language-dependent; may be absent. |
| `ModuleImplementation` | `qualified_name`, `name`, `path`, `implements_module` | Language-dependent; may be absent. |
| `ExternalPackage` | `name`, `version_spec` | Third-party dependency. |

!!! note "Empty ≠ error"
    A correct query against a label/edge that this repo did not populate returns **zero rows**,
    not an error. For example, a PHP project will have `Class`/`Method`/`Interface` nodes but may
    have **no** `Package`, `Union`, `ModuleInterface`, or materialized `IMPLEMENTS`/`EXPORTS`
    edges. Empty results usually mean "not present in this graph," not "wrong query."

### Relationships (mind the direction)

| Source | Edge | Target |
|--------|------|--------|
| `Project`, `Package`, `Folder` | `CONTAINS_PACKAGE` | `Package` |
| `Project`, `Package`, `Folder` | `CONTAINS_FOLDER` | `Folder` |
| `Project`, `Package`, `Folder` | `CONTAINS_FILE` | `File` |
| `Project`, `Package`, `Folder` | `CONTAINS_MODULE` | `Module` |
| `Module` | `DEFINES` | `Class`, `Function` |
| `Class` | `DEFINES_METHOD` | `Method` |
| `Module` | `IMPORTS` | `Module` |
| `Module` | `EXPORTS` | `Class`, `Function` |
| `Module` | `EXPORTS_MODULE` | `ModuleInterface` |
| `Module` | `IMPLEMENTS_MODULE` | `ModuleImplementation` |
| `Class` | `INHERITS` | `Class` |
| `Class` | `IMPLEMENTS` | `Interface` |
| `Method` | `OVERRIDES` | `Method` |
| `ModuleImplementation` | `IMPLEMENTS` | `ModuleInterface` |
| `Project` | `DEPENDS_ON_EXTERNAL` | `ExternalPackage` |
| `Function`, `Method` | `CALLS` | `Function`, `Method` |

Direction matters: it is `Folder -[:CONTAINS_MODULE]-> Module -[:DEFINES]-> Class
-[:DEFINES_METHOD]-> Method`. Writing it backwards matches nothing.

---

## 2. Never use these (hallucination blocklist)

These appear in failed queries but **do not exist** in the schema. Map the intent to the real edge.

| ❌ Hallucinated | ✅ Use instead | Intent |
|----------------|---------------|--------|
| `MOVES`, `CONTAINS` (bare) | `CONTAINS_MODULE` / `CONTAINS_FILE` / `CONTAINS_FOLDER` | containment |
| `EXTENDS`, `SUBCLASS_OF` | `INHERITS` | class inheritance |
| `HAS_METHOD` | `DEFINES_METHOD` | class → method |
| `REFERENCES`, `USES`, `INVOKES` | `CALLS` | call edges |
| `IMPLEMENTED_BY` | `IMPLEMENTS` (Class → Interface) | interface impl |
| labels `Float`, `String`, `Integer`, `Object`, `Number`, `Boolean`, `Variable` | — | these are **values**, not nodes |

There are exactly **15** node labels and **16** relationship types. If a query names anything
else, it is wrong.

---

## 3. Memgraph dialect rules (the #1 source of syntax errors)

Memgraph's parser is ANTLR-based; unsupported syntax fails with messages like
`no viable alternative at input '...'`. The constructs below are **valid Neo4j 5 but invalid here**.

| ❌ Not supported in Memgraph | ✅ Memgraph equivalent |
|------------------------------|------------------------|
| `count { (a)-[:R]->(b) }` subquery | `OPTIONAL MATCH (a)-[:R]->(b) WITH a, count(b) AS n` |
| `collect { ... }` subquery | `WITH a, collect(x) AS items` |
| `EXISTS { MATCH ... }` subquery | `WHERE (a)-[:R]->(b)` or `WHERE exists((a)-[:R]->(b))` |
| Pattern comprehension `[(a)-->(b) \| b.name]` | separate `MATCH` / `OPTIONAL MATCH` + `collect()` |
| `exists(n.prop)` (property existence) | `n.prop IS NOT NULL` |
| `shortestPath()`, `allShortestPaths()` | `[*BFS]`, `[*BFS ..5]`, `[*KSHORTEST 3]` |
| `LIMIT -1`, negative `SKIP`/`LIMIT` | non-negative integers only; **omit** `LIMIT` to return all |
| `n IS :: STRING` type predicate | `valueType(n) = 'STRING'` |
| `[r:!CALLS]` (negated type) | `WHERE type(r) <> 'CALLS'` |
| `percentileCont()`, `stDev()`, `isEmpty()`, `elementId()`, `isNan()` | not available — use `count/sum/avg/min/max` + manual logic |
| `CASE WHEN 'a','b' THEN ...` (multi-value WHEN) | one value per `WHEN`, or `WHEN x IN ['a','b']` |
| Octal literals (`0o17`), `Inf`/`NaN` float literals | use decimal / handle nulls explicitly |

`exists(...)` is supported **only for patterns** (e.g. `exists((a)-[:CALLS]->(b))`), never for
property existence.

---

## 4. Counting and aggregation, the Memgraph way

Only six aggregation functions exist: **`count`, `sum`, `avg`, `min`, `max`, `collect`**.
There is **no `GROUP BY` keyword** — grouping is *implicit*: the grouping key is every
non-aggregated expression in the same `WITH`/`RETURN`.

```cypher
-- count methods per class (groups by c automatically)
MATCH (c:Class)-[:DEFINES_METHOD]->(m:Method)
RETURN c.name AS class, count(m) AS methodCount
ORDER BY methodCount DESC
LIMIT 10;
```

- Count a relationship/degree by **matching the edge** then aggregating in `WITH`/`RETURN` —
  never with a `count{}` subquery.
- Use `count(DISTINCT x)` to de-duplicate.
- Every metric must be a **bound** variable. "Incoming references" is not a thing you can name
  out of thin air — bind it: `OPTIONAL MATCH (x)-[:CALLS]->(target) ... count(x)`.
- Multi-stage aggregation chains through `WITH`:

```cypher
MATCH (c:Class)-[:DEFINES_METHOD]->(m:Method)
WITH c, count(m) AS methodCount
WHERE methodCount > 5
RETURN c.qualified_name, methodCount
ORDER BY methodCount DESC;
```

---

## 5. Query-shape rules (avoid structural errors)

- **No comma cartesian products.** `MATCH (a:Class), (b:Method), (c:File)` builds an N×M×K
  product. To span several labels, match one node and branch with `OR`:
  `MATCH (n) WHERE n:Class OR n:Interface ...`.
- **Always put a label in `MATCH`** (`(c:Class)` not `(c)`) so Memgraph uses `ScanAllByLabel`
  instead of scanning every node.
- **Keep related patterns in one `MATCH`.** Splitting into many `MATCH`/`OPTIONAL MATCH`
  clauses loses uniqueness filters and can multiply rows.
- **Prefer `IN` over `OR` chains:** `WHERE c.name IN ['A','B']` beats
  `WHERE c.name = 'A' OR c.name = 'B'`.
- **Scope by path** with `STARTS WITH` on a `Module`/`Folder`/`File` `path`:
  `WHERE m.path STARTS WITH 'web/modules/custom/commercetools'`.
- **Return only what you need** (`c.qualified_name`, `count(...)`), not whole nodes.
- **Inspect plans** with `EXPLAIN <query>`; measure with `PROFILE <query>` and reduce ScanAll.

---

## 6. Validated recipes

Copy-paste patterns that conform to the schema and the Memgraph dialect.

```cypher
-- Inventory: node counts by label
MATCH (n)
RETURN labels(n) AS label, count(*) AS count
ORDER BY count DESC;
```

```cypher
-- Inventory: edge counts by type
MATCH ()-[r]->()
RETURN type(r) AS relType, count(*) AS count
ORDER BY count DESC;
```

```cypher
-- Classes defined under a path prefix
MATCH (m:Module)-[:DEFINES]->(c:Class)
WHERE m.path STARTS WITH 'web/modules/custom/commercetools'
RETURN c.qualified_name AS class, c.path AS file
ORDER BY class;
```

```cypher
-- Top classes by method count in a subtree
MATCH (m:Module)-[:DEFINES]->(c:Class)-[:DEFINES_METHOD]->(meth:Method)
WHERE m.path STARTS WITH 'web/modules/custom/commercetools'
WITH c, count(meth) AS methodCount
RETURN c.name AS className, methodCount
ORDER BY methodCount DESC
LIMIT 10;
```

```cypher
-- Most-called methods (call-graph centrality)
MATCH (caller)-[:CALLS]->(m:Method)
RETURN m.qualified_name AS method, count(caller) AS callers
ORDER BY callers DESC
LIMIT 20;
```

```cypher
-- Who calls a specific method/function?
MATCH (caller)-[:CALLS]->(target)
WHERE target.name = 'createCustomer'
RETURN caller.qualified_name AS caller, labels(caller) AS kind
ORDER BY caller;
```

```cypher
-- Subclasses of a class
MATCH (sub:Class)-[:INHERITS]->(base:Class)
WHERE base.name = 'EntityBase'
RETURN sub.qualified_name AS subclass;
```

```cypher
-- Implementers of an interface (empty if IMPLEMENTS not materialized for this language)
MATCH (c:Class)-[:IMPLEMENTS]->(i:Interface)
WHERE i.name = 'RepositoryInterface'
RETURN c.qualified_name AS implementer;
```

```cypher
-- Method overrides
MATCH (m:Method)-[:OVERRIDES]->(base:Method)
RETURN m.qualified_name AS method, base.qualified_name AS overrides
LIMIT 25;
```

```cypher
-- External dependencies
MATCH (:Project)-[:DEPENDS_ON_EXTERNAL]->(e:ExternalPackage)
RETURN e.name AS package
ORDER BY package;
```

```cypher
-- Files directly inside a folder
MATCH (f:Folder)-[:CONTAINS_FILE]->(file:File)
WHERE f.path = 'web/modules/custom/commercetools'
RETURN file.name, file.extension
ORDER BY file.name;
```

---

## 7. Case studies: buggy → fixed

Real failures and their corrections. Every fix is the next entry in the recipe book.

### Case 1 — "Central classes under `web/modules/custom/commercetools`"

**Bug:** invented `MOVES` edge, used a `count{ ... }` subquery, reversed the
`Folder → Module → Class` direction → `no viable alternative at input 'count{('`.

```cypher
-- ✅ Fixed: centrality = incoming calls into a class's methods
MATCH (m:Module)-[:DEFINES]->(c:Class)
WHERE m.path STARTS WITH 'web/modules/custom/commercetools'
OPTIONAL MATCH (c)-[:DEFINES_METHOD]->(:Method)<-[:CALLS]-(caller)
WITH c, count(caller) AS incomingCalls
RETURN c.qualified_name AS className, incomingCalls
ORDER BY incomingCalls DESC
LIMIT 50;
```

### Case 2 — "Top classes by methods + incoming references"

**Bug:** non-existent `(:ModuleInterface)-[:EXTENDS]->(:Class)`, the metric
`incoming_references` was never bound, and a module *name* was confused with a folder *path*
→ `Unbound variable: incoming_references`.

```cypher
-- ✅ Fixed: both metrics, each bound via its own OPTIONAL MATCH
MATCH (m:Module)-[:DEFINES]->(c:Class)
WHERE m.path STARTS WITH 'web/modules/custom/commercetools'
OPTIONAL MATCH (c)-[:DEFINES_METHOD]->(meth:Method)
WITH c, count(DISTINCT meth) AS methodCount
OPTIONAL MATCH (c)-[:DEFINES_METHOD]->(:Method)<-[:CALLS]-(caller)
WITH c, methodCount, count(DISTINCT caller) AS incomingReferences
RETURN c.name AS className, methodCount, incomingReferences
ORDER BY methodCount + incomingReferences DESC
LIMIT 5;
```

### Case 3 — "List all node labels with counts"

**Bug:** cartesian `MATCH (n:Project), (m:Package), ...`, hallucinated `Float`/`String`/`Object`
labels, stray non-Cypher tokens, and `LIMIT -1` → `wrong token at position ...` / invalid limit.

```cypher
-- ✅ Fixed: one scan, group by label list
MATCH (n)
RETURN labels(n) AS labels, count(*) AS count
ORDER BY count DESC;
```

---

## 8. Error-message decoder

| Memgraph error | Likely cause | Fix |
|----------------|--------------|-----|
| `no viable alternative at input 'count{('` | `COUNT{}`/`COLLECT{}`/`EXISTS{}` subquery | rewrite with `OPTIONAL MATCH` + `WITH count(...)` |
| `Unbound variable: X` | `X` used in `RETURN`/`ORDER BY` but never matched or aliased | bind it in a `MATCH`/`WITH ... AS X` |
| `wrong token at position N starting with '…'` | stray/non-Cypher characters pasted into the query | remove the junk; re-type the clause |
| invalid / negative `LIMIT` | `LIMIT -1` | use a non-negative integer, or omit `LIMIT` |
| query returns 0 rows (no error) | label/edge not populated, or wrong edge direction | check [schema](../architecture/graph-schema.md) direction; the edge may not exist for this language |

---

## 9. Preferred natural-language phrasings (for the MCP / NL→Cypher)

These phrasings steer the translator toward clean Cypher because they name real edges and scope:

- "Top N classes in `<path>` by method count via `DEFINES_METHOD`"
- "Methods that `CALL` `<Class>.<method>`" / "What calls `<name>`?"
- "Classes that `INHERIT` from `<Class>`" / "Classes that `IMPLEMENT` `<Interface>`"
- "Files under path prefix `'<path>'`" / "Modules whose path starts with `'<path>'`"
- "Count of nodes by label" / "Count of relationships by type"
- "External packages the project `DEPENDS_ON_EXTERNAL`"

Avoid vague asks like "central classes," "things that reference X," or "incoming references"
without naming the concrete edge — they invite hallucinated edges and unbound variables.
Whenever a generated query fails, the **corrected** version belongs in [§6 Recipes](#6-validated-recipes).
