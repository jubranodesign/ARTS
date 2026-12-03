import logging

logger = logging.getLogger(__name__)


def apply_search_replace_patch(content: str, patch_content: str) -> tuple[str | None, str | None]:
    """
    Apply patch_content to file content.

    Accepts SEARCH/REPLACE blocks, or a ``*** Begin Patch`` hunk
    (lines prefixed with ``-``, ``+``, or a leading space).

    Returns (new_content, None) on success, (None, error_message) on failure.
    """
    if patch_content.lstrip().startswith("*** Begin Patch"):
        return _apply_begin_patch(content, patch_content)
    if (
        "<<<<<<< SEARCH" not in patch_content
        or "=======" not in patch_content
        or ">>>>>>> REPLACE" not in patch_content
    ):
        return None, (
            "Error: Invalid patch format. Missing <<<<<<< SEARCH, =======, or >>>>>>> REPLACE."
        )

    try:
        search_part = (
            patch_content.split("<<<<<<< SEARCH")[1].split("=======")[0].strip("\r\n")
        )
        replace_part = (
            patch_content.split("=======")[1].split(">>>>>>> REPLACE")[0].strip("\r\n")
        )

        content = content.replace("\r\n", "\n")
        search_part = search_part.replace("\r\n", "\n")
        replace_part = replace_part.replace("\r\n", "\n")

        search_part = "\n".join([line.rstrip() for line in search_part.split("\n")])

    except IndexError:
        return None, "Error: Could not parse SEARCH/REPLACE blocks. Check the format."

    if search_part in content and search_part != "":
        new_content = content.replace(search_part, replace_part, 1)
    else:
        logger.warning("Full block not found. Falling back to line-by-line matching...")

        search_lines = [line.strip() for line in search_part.split("\n") if line.strip()]
        replace_lines = [line.strip() for line in replace_part.split("\n") if line.strip()]

        new_content = content
        changes_made = False

        for line in search_lines:
            found_line = None
            if line in new_content:
                found_line = line
            elif line.replace("'", '"') in new_content:
                found_line = line.replace("'", '"')
            elif line.replace('"', "'") in new_content:
                found_line = line.replace('"', "'")

            if found_line:
                line_index = search_lines.index(line)
                current_replace = (
                    replace_lines[line_index] if line_index < len(replace_lines) else ""
                )
                new_content = new_content.replace(found_line, current_replace, 1)
                changes_made = True
            else:
                logger.debug("Line ignored (not found in file): %s", line)

        if not changes_made and replace_part != "":
            return None, (
                f"Error: None of the lines in the SEARCH block were found in the file.\n"
                f"AI tried to find lines from:\n{search_part}"
            )

    return new_content, None


def _apply_begin_patch(content: str, patch_content: str) -> tuple[str | None, str | None]:
    """Apply a ``*** Begin Patch`` hunk. ``-`` lines are the search side, ``+`` lines the replace side."""
    hunks = _begin_patch_hunks(patch_content)
    if not hunks:
        return None, "Error: Begin Patch contained no hunks."

    new_content = content.replace("\r\n", "\n")
    for search_lines, replace_lines in hunks:
        search_part = "\n".join(search_lines)
        replace_part = "\n".join(replace_lines)
        if search_part == "":
            return None, "Error: Begin Patch hunk has an empty search block."
        if search_part not in new_content:
            return None, (
                "Error: Begin Patch hunk was not found in the file.\n"
                f"{search_part}"
            )
        new_content = new_content.replace(search_part, replace_part, 1)
    return new_content, None


def _begin_patch_hunks(patch_content: str) -> list[tuple[list[str], list[str]]]:
    hunks: list[tuple[list[str], list[str]]] = []
    search: list[str] = []
    replace: list[str] = []
    in_hunk = False

    def close_hunk() -> None:
        nonlocal search, replace, in_hunk
        if in_hunk:
            hunks.append((search, replace))
        search, replace, in_hunk = [], [], False

    for line in patch_content.replace("\r\n", "\n").split("\n"):
        if line.startswith("@@"):
            close_hunk()
            in_hunk = True
            continue
        if line.startswith("***"):
            close_hunk()
            continue
        if not in_hunk:
            continue
        if line.startswith("+"):
            replace.append(line[1:].rstrip())
        elif line.startswith("-"):
            search.append(line[1:].rstrip())
        elif line.startswith(" "):
            text = line[1:].rstrip()
            search.append(text)
            replace.append(text)
        else:
            text = line.rstrip()
            search.append(text)
            replace.append(text)
    close_hunk()
    return hunks
