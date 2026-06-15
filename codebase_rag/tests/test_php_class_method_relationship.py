import os
from pathlib import Path
from unittest.mock import MagicMock

from codebase_rag.tests.conftest import (
    get_nodes,
    get_relationships,
    run_updater,
)

PHP_SOURCE = """<?php
class Greeter {
    public function hello($name) {
        return $this->format($name);
    }

    private function format($name) {
        return "hi " . $name;
    }
}
"""


def _make_php_project(temp_repo: Path) -> Path:
    project_path = temp_repo / "php_project"
    os.makedirs(project_path)
    (project_path / "Greeter.php").write_text(PHP_SOURCE)
    return project_path


def test_php_methods_become_method_nodes(
    temp_repo: Path, mock_ingestor: MagicMock
) -> None:
    """PHP `method_declaration` nodes must be ingested as Method nodes."""
    project_path = _make_php_project(temp_repo)
    run_updater(project_path, mock_ingestor, skip_if_missing="php")

    method_nodes = get_nodes(mock_ingestor, "Method")
    method_names = {call[0][1].get("name") for call in method_nodes}

    assert {"hello", "format"} <= method_names, (
        f"expected PHP methods to be extracted, got {method_names}"
    )


def test_php_defines_method_relationship_is_created(
    temp_repo: Path, mock_ingestor: MagicMock
) -> None:
    """Each PHP method must be linked to its class via DEFINES_METHOD."""
    project_path = _make_php_project(temp_repo)
    run_updater(project_path, mock_ingestor, skip_if_missing="php")

    defines_method = get_relationships(mock_ingestor, "DEFINES_METHOD")
    # Both edges should originate from a Class node.
    sources = {call.args[0][0] for call in defines_method}
    targets = {call.args[2][0] for call in defines_method}

    assert len(defines_method) == 2, (
        f"expected 2 DEFINES_METHOD edges, got {len(defines_method)}"
    )
    assert sources == {"Class"}
    assert targets == {"Method"}
