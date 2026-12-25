"""Run standalone checks with isolated scratch folders and reliable exit status."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
CHECKS = (
    'inbox_checks.py', 'password_checks.py', 'page_picture_checks.py', 'flag_code_checks.py', 'outline_bookmark_checks.py', 'note_label_checks.py', 'ocr_confidence_checks.py', 'saved_content_checks.py',
    'bug_checks.py', 'flag_checks.py', 'structure_checks.py',
    'false_table_checks.py', 'word_table_checks.py', 'script_checks.py', 'superscript_checks.py', 'pdf_layout_checks.py', 'fraction_checks.py', 'formula_checks.py', 'root_accent_checks.py', 'script_stack_checks.py', 'formula_layout_checks.py', 'equation_layout_checks.py', 'equation_safety_checks.py', 'inline_equation_checks.py', 'layout_table_checks.py', 'inline_fraction_checks.py', 'line_end_fraction_checks.py', 'two_column_fraction_checks.py', 'orientation_checks.py', 'rotated_scan_checks.py', 'scan_table_block_checks.py', 'scan_table_label_checks.py', 'scan_table_rows_checks.py','kept_table_checks.py', 'scan_layer_checks.py', 'refilled_table_checks.py', 'ligature_checks.py', 'empty_set_checks.py', 'cmex_checks.py', 'unmapped_glyph_checks.py', 'indentation_checks.py', 'chart_label_checks.py', 'vector_chart_checks.py', 'vector_table_checks.py', 'banded_table_checks.py', 'set9_fix_checks.py', 'table_fault_checks.py', 'table_rows_checks.py', 'chart_style_checks.py', 'figure_text_checks.py', 'figure_glyph_checks.py', 'review_fix_checks.py', 'cross_check_checks.py',
    'logo_checks.py', 'sign_arrow_checks.py', 'package_checks.py', 'vlm_checks.py', 'merge_checks.py', 'refactor_checks.py', 'reading_order_checks.py', 'text_cache_checks.py', 'underscore_order_checks.py',
    'word_reader_checks.py', 'xlsx_reader_checks.py', 'pptx_reader_checks.py', 'legacy_office_checks.py',
    'web_checks.py',
    'pdf_adversarial_checks.py', 'sheet_adversarial_checks.py',
    'surface_adversarial_checks.py', 'fallback_adversarial_checks.py', 'thin_image_ocr_checks.py', 'ocr_engine_checks.py', 'optional_ocr_checks.py', 'ocr_prepare_checks.py', 'medium_escalation_checks.py', 'scan_resolution_checks.py', 'plain_rule_table_checks.py', 'set7_table_checks.py', 'noisy_columns_checks.py', 'table_script_checks.py', 'drawn_underscore_checks.py', 'ocr_reading_order_checks.py', 'thin_rule_checks.py', 'review_fix_2_checks.py', 'split_script_cell_checks.py', 'column_page_checks.py', 'text_layer_checks.py', 'text_layer_repair_checks.py', 'non_pdf_gap_checks.py', 'shape_reading_checks.py', 'outline_label_checks.py', 'line_join_checks.py', 'tall_bracket_checks.py', 'margin_slug_checks.py', 'inline_word_space_checks.py',
    'glyph_ink_checks.py', 'script_fraction_checks.py', 'side_column_checks.py', 'layout_fault_checks.py', 'picture_label_checks.py', 'bar_and_tree_checks.py',
    'line_prefix_checks.py', 'review_fix_3_checks.py', 'set10_fix_checks.py', 'set11_fix_checks.py', 'set58_review_checks.py', 'repeat_note_checks.py', 'loose_glyph_checks.py', 'heading_section_checks.py', 'stable_grouping_checks.py', 'open_rule_table_checks.py', 'set12_fix_checks.py', 'set12_review_checks.py', 'line_position_checks.py', 'column_parts_checks.py', 'set14_fix_checks.py', 'stepped_rule_table_checks.py',
    'statistics_table_checks.py', 'contents_and_sign_checks.py', 'boxed_and_listed_table_checks.py', 'budget_columns_checks.py', 'quiet_flag_checks.py', 'code_listing_checks.py',
<<<<<<< Updated upstream
    'capital_and_cell_fraction_checks.py', 'page_order_checks.py', 'first_reading_checks.py',
=======
    'capital_and_cell_fraction_checks.py', 'page_order_checks.py', 'ocr_repeat_checks.py',
>>>>>>> Stashed changes
    'side_heading_checks.py',
    'table_heading_shape_checks.py', 'parallel_checks.py', 'slide_fault_checks.py', 'slide_formula_checks.py', 'scaling_notation_checks.py',
    'office_display_checks.py', 'ruled_row_checks.py', 'shaded_table_checks.py', 'lost_space_checks.py',
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--wheel', type=Path, help='built wheel for the package-content check')
    parser.add_argument('--installed', action='store_true', help='also test the installed CLI outside the checkout')
    parser.add_argument('--cli', type=Path, help='installed console executable, if it is not on PATH')
    parser.add_argument('--timeout', type=int, default=600, help='maximum seconds per check script (default: 600)')
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    if args.wheel and not args.wheel.is_file():
        parser.error('--wheel must name an existing wheel')
    if args.cli and not args.installed:
        parser.error('--cli requires --installed')
    scratch = ROOT / 'tmp'
    scratch.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix='checks-', dir=scratch))
    checks = list(CHECKS) + (['installed_checks.py'] if args.installed else [])
    results = []
    print(f'Check logs: {output}', flush=True)
    for name in checks:
        work = output / Path(name).stem
        work.mkdir()
        env = dict(os.environ, TEMP=str(work), TMP=str(work), PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
        command = [sys.executable, str(ROOT / 'tests' / name)]
        if name == 'package_checks.py' and args.wheel:
            command.append(str(args.wheel.resolve()))
        if name == 'installed_checks.py' and args.cli:
            command += ['--cli', str(args.cli.resolve())]
        grouped = os.environ.get('GITHUB_ACTIONS') == 'true'
        print(f'::group::{name}' if grouped else f'\nRunning {name}', flush=True)
        start = time.monotonic()
        abort = False
        # A file avoids waiting forever on pipe handles inherited by descendants.
        log_path = work / 'output.log'
        with log_path.open('w', encoding='utf-8') as stream:
            try:
                process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=stream,
                                           stderr=subprocess.STDOUT, start_new_session=os.name != 'nt')
                try:
                    code = process.wait(timeout=args.timeout)
                except subprocess.TimeoutExpired:
                    code = 124
                    stream.write(f'\nTimed out after {args.timeout} seconds; stopping the owned process tree.\n')
                    stream.flush()
                    try:
                        if os.name == 'nt':
                            taskkill = Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/taskkill.exe'
                            stopped = subprocess.run([str(taskkill), '/PID', str(process.pid), '/T', '/F'],
                                                     stdout=stream, stderr=subprocess.STDOUT, timeout=15)
                            if stopped.returncode:
                                raise RuntimeError('Could not confirm process-tree termination')
                        else:
                            os.killpg(process.pid, signal.SIGKILL)
                        process.wait(timeout=15)
                    except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
                        if process.poll() is None:
                            process.kill()
                        stream.write(f'Cleanup failed: {exc}. Remaining checks will not run.\n')
                        abort = True
            except OSError as exc:
                code = 1
                stream.write(f'Could not start check: {exc}\n')
        elapsed = round(time.monotonic() - start, 2)
        log = log_path.read_text(encoding='utf-8', errors='replace')
        results.append({'script': name, 'exit_code': code, 'seconds': elapsed})
        (output / 'summary.json').write_text(json.dumps(results, indent=2), encoding='utf-8')
        print(log, end='' if log.endswith('\n') else '\n', flush=True)
        print(f'{"PASS" if code == 0 else "FAIL"} {name} ({elapsed}s)', flush=True)
        if grouped:
            print('::endgroup::', flush=True)
        if abort:
            break
    failed = [item['script'] for item in results if item['exit_code']]
    print(f'\n{len(results) - len(failed)}/{len(results)} check scripts passed. Logs: {output}', flush=True)
    if failed:
        print('Failed: ' + ', '.join(failed), file=sys.stderr)
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
