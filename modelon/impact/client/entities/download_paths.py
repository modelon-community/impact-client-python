import os
import tempfile

from modelon.impact.client import exceptions


def new_download_dir() -> str:
    """Creates a new temporary folder that only the current user can access.

    A fixed, shared folder would let another user on the same machine create it first,
    or replace it with a link, and so read or redirect the downloads.

    """
    return tempfile.mkdtemp(prefix="impact-downloads-")


def assert_plain_file_name(file_name: str) -> None:
    """Raises UnsafeFileNameError unless file_name names a file without any folder.

    File names come from the server, so a name such as '../name' or an absolute path
    would otherwise write outside the chosen download folder.

    """
    has_folder = (
        "/" in file_name or "\\" in file_name or os.path.splitdrive(file_name)[0] != ""
    )
    if has_folder or file_name in ("", ".", ".."):
        raise exceptions.UnsafeFileNameError(
            f"Refusing to download to '{file_name}': it is not a plain file name."
        )
