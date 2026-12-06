import { createWorker, OEM } from 'tesseract.js';
import workerPath from 'tesseract.js/dist/worker.min.js?url';
import corePath from 'tesseract.js-core/tesseract-core-lstm.wasm.js?url';
import languageFile from '@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz?url';

self.onmessage = async ({ data: image }) => {
  try {
    let onError;
    const failure = new Promise((_, reject) => { onError = reject; });
    const ocr = createWorker('eng', OEM.LSTM_ONLY, {
      workerPath,
      corePath,
      langPath: new URL('.', new URL(languageFile, self.location.href)).href.replace(/\/$/, ''),
      workerBlobURL: false,
      errorHandler: onError,
    });
    const worker = await Promise.race([ocr, failure]);
    const result = await Promise.race([worker.recognize(image), failure]);
    self.postMessage({ text: result.data.text });
  } catch {
    self.postMessage({ error: 'Could not read this image. Try a sharper screenshot or a PDF with selectable text.' });
  }
};
