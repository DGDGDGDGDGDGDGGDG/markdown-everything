const $ = (selector) => document.querySelector(selector);
const engine = $('#engine');
const loading = $('#loading');
const input = $('#files');
const drop = $('#drop');
const jobs = new Map(); // id -> { item, name }
let nextId = 0;
let broken = '';

const announce = (text) => { $('#announcer').textContent = text; };

const worker = new Worker('worker.js', { type: 'module' });

function engineFailed(reason) {
  broken = 'The converter could not load. Check the connection and reload the page.';
  engine.textContent = `${broken} ${reason}`;
  loading.hidden = true;
  announce(broken);
  for (const id of jobs.keys()) fail(id, broken);
}

worker.addEventListener('error', () => engineFailed(''));
worker.addEventListener('message', ({ data }) => {
  if (data.type === 'ready') {
    engine.textContent = 'Converter ready.';
    loading.hidden = true;
  } else if (data.type === 'failed') {
    engineFailed(`(${data.message})`);
  } else if (data.type === 'error') {
    fail(data.id, `Could not convert this file. ${data.message}`);
  } else if (data.type === 'result') {
    finish(data);
  }
});

function fail(id, message) {
  const { item, name } = jobs.get(id);
  jobs.delete(id);
  item.classList.add('failed');
  item.querySelector('.state').textContent = message;
  announce(`${name}: ${message}`);
}

function finish({ id, markdown, flags }) {
  const { item, name } = jobs.get(id);
  jobs.delete(id);
  const summary = flags.length
    ? `Converted. ${flags.length} ${flags.length === 1 ? 'place' : 'places'} to check in the original.`
    : 'Converted. Nothing was flagged, which does not guarantee nothing was missed.';
  item.querySelector('.state').textContent = summary;

  const outputName = `${name.replace(/\.[^.]+$/, '')}.md`;
  const link = item.querySelector('.download');
  link.href = URL.createObjectURL(new Blob([markdown], { type: 'text/markdown' }));
  link.download = outputName;
  link.setAttribute('aria-label', `Download .md: ${outputName}`);

  const copy = item.querySelector('.copy');
  copy.setAttribute('aria-label', `Copy: ${outputName}`);
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(markdown);
      announce(`Copied ${outputName}`);
      copy.textContent = 'Copied';
    } catch {
      announce('Copying was blocked. Use Download instead.');
      copy.textContent = 'Copy blocked';
    }
    setTimeout(() => { copy.textContent = 'Copy'; }, 2000);
  });

  if (flags.length) {
    const details = item.querySelector('.flagged');
    details.querySelector('summary').textContent = 'Places to check';
    details.querySelector('ul').append(...flags.map(({ where, reason }) => {
      const line = document.createElement('li');
      line.textContent = `${where}: ${reason}`;
      return line;
    }));
    details.hidden = false;
  }

  // textContent only: document text must never be read as HTML.
  item.querySelector('pre').textContent = markdown;
  item.querySelector('.preview').hidden = false;
  item.querySelector('.actions').hidden = false;
  announce(`${name}: ${summary}`);
}

function add(files) {
  for (const file of files) {
    const id = nextId++;
    const item = $('#result').content.firstElementChild.cloneNode(true);
    item.querySelector('.name').textContent = file.name;
    item.querySelector('.state').textContent = 'Converting…';
    $('#results').prepend(item);
    jobs.set(id, { item, name: file.name });
    if (broken) fail(id, broken);
    else worker.postMessage({ id, file });
  }
}

input.addEventListener('change', () => {
  add(input.files);
  input.value = ''; // so the same file can be chosen again
});

// Without this, a file dropped beside the box would make the browser open it.
for (const type of ['dragover', 'drop']) {
  addEventListener(type, (event) => {
    if (!event.dataTransfer?.types.includes('Files')) return;
    event.preventDefault();
    if (!drop.contains(event.target)) event.dataTransfer.dropEffect = 'none';
  });
}
drop.addEventListener('dragover', () => drop.classList.add('over'));
drop.addEventListener('dragleave', (event) => {
  if (!drop.contains(event.relatedTarget)) drop.classList.remove('over');
});
drop.addEventListener('drop', (event) => {
  event.preventDefault();
  drop.classList.remove('over');
  add(event.dataTransfer.files);
});
