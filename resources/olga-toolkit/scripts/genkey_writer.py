"""
genkey_writer.py — Change one value of an OLGA .genkey file and nothing else.

The case is read by the app's own GENKEY reader, so a value continued over several lines, a
comment, the line ends and the text encoding all stay as they are. A change that cannot be made
exactly is refused and no file is written.

Usage (CLI):
    python genkey_writer.py <file.genkey> <KEYWORD> <KEY> <value> [--label LABEL] [--component TAG]

Examples:
    python genkey_writer.py case.genkey INTEGRATION ENDTIME "96 h"
    python genkey_writer.py case.genkey PIPE DIAMETER "0.6 ft" --label Pipe_1 --component FLOWPATH_1

Exit codes:
    0 — written
    1 — the file is missing or cannot be read
    2 — no such keyword and key
    3 — refused: the name matches more than once, the unit is missing, or the value does not fit
"""

import argparse
import sys
from pathlib import Path

try:
    from olga_companion import genkey_edit, genkey_text
except ImportError:
    # The toolkit in the source tree, run by a Python that does not have the app installed.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
    from olga_companion import genkey_edit, genkey_text


class GenkeyWriter:
    """Edits one .genkey in memory; `save` writes it back in the encoding it was read in."""

    def __init__(self, filepath: str):
        self.filepath = str(filepath)
        self.text, self.encoding = genkey_text.decode(Path(filepath).read_bytes())

    def set_parameter(self, keyword: str, key: str, value: str,
                      label: str = None, component: str = None) -> bool:
        """Set KEY=value on the one statement named. False when it does not exist;
        GenkeyEditError when the change cannot be made exactly."""
        try:
            self.text = genkey_edit.set_value(self.text, keyword, key, str(value), label, component)
        except genkey_edit.GenkeyTargetMissing:
            return False
        return True

    def set_pipe_parameter(self, flowpath_label: str, pipe_label: str, key: str, value: str) -> bool:
        """Set KEY=value on one PIPE of one flowpath."""
        return self.set_parameter("PIPE", key, value, label=pipe_label, component=flowpath_label)

    def set_node_parameter(self, node_label: str, key: str, value: str) -> bool:
        """Set KEY=value on the PARAMETERS of one node."""
        return self.set_parameter("PARAMETERS", key, value, component=node_label)

    def save(self, filepath: str = None) -> str:
        """Write the text to `filepath` (default: the file it came from) and return the path."""
        out_path = str(filepath) if filepath else self.filepath
        Path(out_path).write_bytes(self.text.encode(self.encoding))
        return out_path


def main():
    parser = argparse.ArgumentParser(description="Change one KEY=VALUE of an OLGA .genkey file.")
    parser.add_argument("filepath", help="Path to the .genkey file")
    parser.add_argument("keyword", help="Keyword to find (e.g. INTEGRATION, PIPE)")
    parser.add_argument("key", help="Parameter key to modify (e.g. ENDTIME, DIAMETER)")
    parser.add_argument("value", help="New value with its unit (e.g. '96 h', ON, '(1, 2) m')")
    parser.add_argument("--label", default=None,
                        help="LABEL of the specific keyword instance to modify")
    parser.add_argument("--component", default=None,
                        help="TAG or LABEL of the flowpath or node the keyword is in")
    parser.add_argument("--output", default=None,
                        help="Output filepath (default: overwrite input)")
    args = parser.parse_args()
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    if not Path(args.filepath).exists():
        print(f"Error: file not found: {args.filepath}", file=sys.stderr)
        sys.exit(1)
    try:
        writer = GenkeyWriter(args.filepath)
        success = writer.set_parameter(args.keyword, args.key, args.value, args.label, args.component)
    except genkey_text.GenkeyTextError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
    except genkey_edit.GenkeyEditError as exc:
        print(f"Refused: {exc}", file=sys.stderr)
        sys.exit(3)
    if not success:
        named = "".join(f" ({kind}={name})" for kind, name in (("LABEL", args.label), ("COMPONENT", args.component)) if name)
        print(f"Warning: {args.keyword}{named} KEY={args.key} not found.", file=sys.stderr)
        sys.exit(2)
    print(f"Written: {writer.save(args.output)}")


if __name__ == "__main__":
    main()
