# PHP edge-coverage diagnostics. One query per line (# lines and blanks ignored).
# Run all of them as raw Cypher (no LLM):
#   uv run python scripts/cypher_eval.py -c -f scripts/php_diagnostics.cypher
#
# Language is derived from the file extension on each node's `path` property.
# Baseline captured 2026-06-15: php has 108 classes but 0 methods / 0 DEFINES_METHOD.
# After fixing PHP method extraction, the php rows below should look like js.

# 1) Class nodes by language (baseline; php should be non-zero -- classes DO get created)
MATCH (c:Class) WITH CASE WHEN c.path ENDS WITH '.php' THEN 'php' WHEN c.path ENDS WITH '.js' THEN 'js' WHEN c.path ENDS WITH '.ts' THEN 'ts' WHEN c.path ENDS WITH '.py' THEN 'py' ELSE 'other' END AS lang RETURN lang, count(*) AS classes ORDER BY classes DESC

# 2) Method nodes by language (THE BUG: php is missing entirely -> expect no 'php' row)
MATCH (m:Method) WITH CASE WHEN m.path ENDS WITH '.php' THEN 'php' WHEN m.path ENDS WITH '.js' THEN 'js' WHEN m.path ENDS WITH '.ts' THEN 'ts' WHEN m.path ENDS WITH '.py' THEN 'py' ELSE 'other' END AS lang RETURN lang, count(*) AS methods ORDER BY methods DESC

# 3) DEFINES_METHOD edges by language of the owning class (expect no 'php' row)
MATCH (c:Class)-[:DEFINES_METHOD]->(:Method) WITH CASE WHEN c.path ENDS WITH '.php' THEN 'php' WHEN c.path ENDS WITH '.js' THEN 'js' WHEN c.path ENDS WITH '.ts' THEN 'ts' WHEN c.path ENDS WITH '.py' THEN 'py' ELSE 'other' END AS lang RETURN lang, count(*) AS defines_method_edges ORDER BY defines_method_edges DESC

# 4) What do PHP classes point to? (expect 0 rows -> classes are inert, body never parsed)
MATCH (c:Class)-[r]->(x) WHERE c.path ENDS WITH '.php' RETURN type(r) AS rel, labels(x) AS target, count(*) AS n ORDER BY n DESC

# 5) Function nodes by language (php has only top-level functions, no class members)
MATCH (f:Function) WITH CASE WHEN f.path ENDS WITH '.php' THEN 'php' WHEN f.path ENDS WITH '.js' THEN 'js' WHEN f.path ENDS WITH '.ts' THEN 'ts' WHEN f.path ENDS WITH '.py' THEN 'py' ELSE 'other' END AS lang RETURN lang, count(*) AS functions ORDER BY functions DESC

# 6) CALLS edges by language of the caller
MATCH (caller)-[:CALLS]->() WITH CASE WHEN caller.path ENDS WITH '.php' THEN 'php' WHEN caller.path ENDS WITH '.js' THEN 'js' WHEN caller.path ENDS WITH '.ts' THEN 'ts' WHEN caller.path ENDS WITH '.py' THEN 'py' ELSE 'other' END AS lang RETURN lang, count(*) AS calls ORDER BY calls DESC

# 7) For PHP, which node types make CALLS? (expect only Module -> never Method/Class)
MATCH (caller)-[:CALLS]->() WHERE caller.path ENDS WITH '.php' RETURN labels(caller) AS caller_label, count(*) AS calls ORDER BY calls DESC

# 8) Symptom reproduction: methods of a specific PHP class (expect 0 until fixed)
MATCH (c:Class) WHERE c.name = 'CommercetoolsApiService' OPTIONAL MATCH (c)-[:DEFINES_METHOD]->(m:Method) RETURN c.qualified_name AS class, count(m) AS methods

# 9) Single pass/fail metric: PHP classes with no methods (should fall to ~0 after fix)
MATCH (c:Class) WHERE c.path ENDS WITH '.php' AND NOT (c)-[:DEFINES_METHOD]->() RETURN count(*) AS php_classes_without_methods

# 10) Control: same metric for JS (should already be low -> proves the query is sound)
MATCH (c:Class) WHERE c.path ENDS WITH '.js' AND NOT (c)-[:DEFINES_METHOD]->() RETURN count(*) AS js_classes_without_methods
