const COURSE_TOKEN = /\b(?:[A-Z]{2,5}[ \t.:-]+|[A-Z]{4})(?:[A-Z]{1,2}[ \t]*)?\d{4}(?:[A-Z]{1,2})?\b/i;

export async function readTranscriptImage(file, signal) {
  const image = await createImageBitmap(file);
  const canvas = document.createElement('canvas');
  try {
    signal.throwIfAborted();
    const scale = Math.min(1, 3000 / Math.max(image.width, image.height));
    canvas.width = Math.max(1, Math.round(image.width * scale));
    canvas.height = Math.max(1, Math.round(image.height * scale));
    const context = canvas.getContext('2d', { alpha: false });
    if (!context) throw new Error('This browser could not open the image reader.');
    context.fillStyle = 'white';
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(image, 0, 0, canvas.width, canvas.height);
  } finally {
    image.close();
  }
  const page = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
  signal.throwIfAborted();
  if (!page) throw new Error('Could not prepare this image. Try a PNG or JPEG screenshot.');

  const worker = new Worker(new URL('./transcriptOcr.worker.js', import.meta.url), { type: 'module' });
  let cancelWorker;
  return new Promise((resolve, reject) => {
    cancelWorker = () => reject(signal.reason);
    signal.addEventListener('abort', cancelWorker, { once: true });
    worker.onmessage = ({ data }) => {
      if (data.error) {
        reject(new Error(data.error));
        return;
      }
      const rows = [];
      for (const line of data.text.split('\n')) {
        const course = COURSE_TOKEN.exec(line);
        if (course) rows.push(line.slice(course.index));
      }
      resolve(rows.join('\n'));
    };
    worker.onerror = () => reject(new Error('Could not start the image reader. Reload and try again.'));
    worker.postMessage(page);
  }).finally(() => {
    worker.terminate();
    signal.removeEventListener('abort', cancelWorker);
  });
}
