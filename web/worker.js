// Runs Python off the main thread, so the page stays responsive while converting.
// Imported inside start(), not at the top: a top-level import is checked against the
// page's policy, which allows no other site, and a failure could not be reported.
const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs';

const MODULES = [
  'convert.py', 'office.py', 'sheets.py', 'docx_reader.py', 'pptx_reader.py',
  'xlsx_reader.py', 'conversion_metadata.py', 'web_convert.py',
  'flagcodes.py', 'picture_text.py', 'positions.py',
];

async function start() {
  const { loadPyodide } = await import(PYODIDE);
  const pyodide = await loadPyodide();
  await pyodide.loadPackage(['beautifulsoup4', 'pillow']);
  pyodide.FS.mkdirTree('/app');
  pyodide.FS.mkdirTree('/upload');
  await Promise.all(MODULES.map(async (name) => {
    const response = await fetch(`py/${name}`);
    if (!response.ok) throw new Error(`Could not load ${name} (HTTP ${response.status})`);
    pyodide.FS.writeFile(`/app/${name}`, await response.text());
  }));
  pyodide.runPython("import sys; sys.path.insert(0, '/app'); import web_convert");
  return pyodide;
}

const ready = start();
ready.then(
  () => postMessage({ type: 'ready' }),
  (error) => postMessage({ type: 'failed', message: String(error.message ?? error) }),
);

// Python runs one job at a time: each call below finishes before the next message.
addEventListener('message', async ({ data: { id, file } }) => {
  let pyodide;
  try {
    pyodide = await ready;
  } catch {
    return; // already reported as 'failed'
  }
  const path = `/upload/${file.name.replace(/[\\/]/g, '_')}`;
  try {
    pyodide.FS.writeFile(path, new Uint8Array(await file.arrayBuffer()));
    const convert = pyodide.pyimport('web_convert');
    const result = JSON.parse(convert.convert_upload(path));
    convert.destroy();
    postMessage({ type: 'result', id, ...result });
  } catch (error) {
    // A Python traceback ends with the line that says what went wrong.
    const message = String(error.message ?? error).trim().split('\n').pop();
    postMessage({ type: 'error', id, message });
  } finally {
    if (pyodide.FS.analyzePath(path).exists) pyodide.FS.unlink(path);
  }
});
