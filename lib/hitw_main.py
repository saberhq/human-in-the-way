"""The one entry file for the hooks and the command-line tool.

Started only as `python3 -I <this file> hook <event>` or `python3 -I <this file> <command> ...`.
This file stays readable by any Python 3, so that an old one reaches the version check.
"""
import sys

NEEDS = (3, 9)


def log_failure(error):
    """Write the error's class name, and nothing else of it, to the project's hook log; never fail for failing to."""
    try:
        from hitw import paths, store

        root = paths.hook_root()
        if root is not None:
            store.log_error(root, paths.HOOK_LOG, error)
    except BaseException:
        pass


def main(argv):
    is_hook = bool(argv) and argv[0] == "hook"
    # Under the login service every refusal before the server exits 0, so that the system does not loop on it.
    as_service = "--service" in argv
    if sys.version_info < NEEDS:
        if is_hook:
            return 0
        sys.stderr.write(
            "hitw: needs Python %d.%d or later; this is %d.%d\n" % (NEEDS + tuple(sys.version_info[:2]))
        )
        return 0 if as_service else 1

    import os

    lib = os.path.dirname(os.path.realpath(__file__))
    if lib not in sys.path:
        sys.path.insert(0, lib)

    if is_hook:
        # A hook never fails a session, whatever happens inside it.
        try:
            from hitw import hook

            hook.main(argv[1:])
        except BaseException as error:
            log_failure(error)
        return 0

    try:
        from hitw import cli
    except Exception:
        if as_service:
            return 0
        raise

    return cli.main(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
