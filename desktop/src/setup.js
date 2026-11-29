const input = document.getElementById('url');
const message = document.getElementById('message');
const buttons = [document.getElementById('test'), document.getElementById('save')];

function show(text, kind) {
  message.textContent = text;
  message.className = kind;
}

async function run(action) {
  buttons.forEach((b) => { b.disabled = true; });
  show('Connecting…', '');
  try {
    const result = await window.setup[action](input.value);
    if (!result.ok) show(result.message, 'error');
    else if (result.warning) show(`Connected to ${result.serverUrl}. ${result.warning}`, 'warn');
    else show(`Connected to ${result.serverUrl}.`, 'ok');
  } catch {
    show('Something went wrong. Try again.', 'error');
  } finally {
    buttons.forEach((b) => { b.disabled = false; });
  }
}

document.getElementById('test').addEventListener('click', () => run('test'));
document.getElementById('form').addEventListener('submit', (event) => {
  event.preventDefault();
  run('save');
});
window.setup.current().then((url) => { if (url) input.value = url; });
