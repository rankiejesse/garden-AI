for (const summary of document.querySelectorAll('summary[data-read-url]')) {
  summary.parentElement.addEventListener('toggle', async () => {
    if (!summary.parentElement.open || !summary.dataset.readUrl) return;
    try {
      const response = await fetch(summary.dataset.readUrl);
      if (response.ok) {
        summary.querySelector('.unread-mark')?.remove();
        delete summary.dataset.readUrl;
      }
    } catch {
      // Keep the unread mark so opening the announcement again can retry.
    }
  });
}
