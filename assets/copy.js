if (window.isSecureContext && navigator.clipboard) {
  for (const command of document.querySelectorAll('.command')) {
    const button = document.createElement('button');
    button.className = 'button copy';
    button.type = 'button';
    button.textContent = 'Copy commands';

    const status = document.createElement('span');
    status.className = 'copy-status';
    status.setAttribute('role', 'status');

    button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(command.querySelector('code').textContent.trim());
        status.textContent = 'Copied';
      } catch {
        status.textContent = 'Select and copy the commands above.';
      }
    });
    command.append(button, status);
  }
}
