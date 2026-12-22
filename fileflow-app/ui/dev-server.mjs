import { createServer } from 'vite';

try {
  const server = await createServer({
    server: { host: '127.0.0.1', port: 5173, strictPort: false },
  });
  await server.listen();
  const url = server.resolvedUrls?.local?.[0];
  if (!url) throw new Error('Vite did not provide a local URL.');
  // Tell the Python launcher our actual bound port, including Vite's fallback.
  process.stdout.write(`__FILEFLOW_READY__${JSON.stringify({ url })}\n`);
  server.printUrls();
} catch (error) {
  console.error(error);
  process.exitCode = 1;
}
