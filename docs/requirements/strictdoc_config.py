from strictdoc.core.project_config import ProjectConfig


def create_config():
    return ProjectConfig(
        project_title="Plasticity",
        project_features=["TABLE_SCREEN", "TRACEABILITY_SCREEN", "TRACEABILITY_MATRIX_SCREEN",
                          "REQUIREMENT_TO_SOURCE_TRACEABILITY"],
        include_doc_paths=["docs/requirements/**"],
        include_source_paths=["src/**", "tests/**"],
    )
