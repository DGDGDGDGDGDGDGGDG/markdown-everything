"""A single command for the existing document conversion tools."""
import argparse
import importlib
import sys

COMMANDS = {
    'convert': ('convert', 'Convert files beside their originals and list places to check'),
    'pdf': ('pdf_pipeline', 'Extract a PDF into a page review folder'),
    'pages': ('pages', 'Read selected pages from a page review folder'),
    'office': ('office', 'Extract Word or PowerPoint into a page review folder'),
    'inbox': ('inbox', 'Convert or watch an inbox and mark review items done'),
    'review': ('vlm', 'Review flagged places of an output folder with a local VLM (opt-in)'),
    'merge': ('merge', 'Merge Markdown files in a chosen order into one document'),
    'mcp': ('mcp_server', 'Serve the converter to agents over MCP (needs the mcp extra)'),
}


def main(argv=None):
    """Dispatch without modifying the process argument list."""
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog='markdown-converter',
        description='Convert documents locally and review completeness flags.',
        epilog='Run markdown-converter COMMAND --help for command usage.',
    )
    parser.add_argument('--version', action='version', version='%(prog)s 0.1.0')
    commands = parser.add_subparsers(dest='command', metavar='COMMAND', required=True)
    for name, (_, description) in COMMANDS.items():
        commands.add_parser(name, help=description, add_help=False)
    # Only parse the command selector. The selected tool owns its options.
    selected = parser.parse_args(args[:1])
    module = importlib.import_module(COMMANDS[selected.command][0])
    return module.main(args[1:])
