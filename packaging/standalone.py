"""Entry point of the standalone Windows program.

Files dropped on the program (or named after it) are converted; a double click asks for
files; a command name (convert, pdf, pages, office, inbox, review, merge) works as in the
installed command line tool.
"""
import multiprocessing
import sys

from markdown_converter import cli


def dispatch(args):
    """Return ('cli', args) for a command or help request, ('convert', args) for files."""
    if not args:
        return 'choose', []
    if args[0] in cli.COMMANDS or args[0] in ('-h', '--help', '--version'):
        return 'cli', args
    return 'convert', args


def owns_window():
    """True when the program opened its own console window, which closes when it ends."""
    if sys.platform != 'win32' or not sys.stdin or not sys.stdin.isatty():
        return False
    import ctypes
    processes = (ctypes.c_uint * 8)()
    # A one-file build runs as two processes: the unpacker and the program itself.
    unpacked = getattr(sys, '_MEIPASS', '')
    own = 1 if unpacked.startswith(sys.executable.rsplit('\\', 1)[0] + '\\') else 2
    return 0 < ctypes.windll.kernel32.GetConsoleProcessList(processes, 8) <= own


def choose_files():
    import tkinter
    from tkinter import filedialog
    window = tkinter.Tk()
    window.withdraw()
    window.attributes('-topmost', True)
    try:
        return list(filedialog.askopenfilenames(parent=window, title='Choose files to convert to Markdown'))
    finally:
        window.destroy()


def run(args):
    kind, args = dispatch(args)
    if kind == 'cli':
        return cli.main(args)
    if kind == 'choose':
        if not owns_window():
            return cli.main(['--help'])
        print('Choose the files to convert. You can also drag files onto the program.')
        args = choose_files()
        if not args:
            return 0
    import convert
    return convert.main(args)


def main():
    multiprocessing.freeze_support()
    pause = owns_window()
    try:
        return run(sys.argv[1:])
    except Exception:
        import traceback
        traceback.print_exc()
        return 1
    finally:
        if pause:
            try:
                input('\nPress Enter to close.')
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == '__main__':
    sys.exit(main())
