// Раздаёт собранный React-клиент; неизвестные пути отдают index.html (маршруты SPA).
const http = require('http');
const fs = require('fs');
const path = require('path');

const root = path.resolve(__dirname, '../client/build');
const port = Number(process.env.CLIENT_PORT || 3000);

const TYPES = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'text/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.json': 'application/json',
    '.map': 'application/json',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.svg': 'image/svg+xml',
    '.ico': 'image/x-icon',
    '.woff': 'font/woff',
    '.woff2': 'font/woff2',
    '.ttf': 'font/ttf',
    '.txt': 'text/plain; charset=utf-8',
};

http.createServer((req, res) => {
    let urlPath;
    try {
        urlPath = decodeURIComponent(req.url.split('?')[0]);
    } catch {
        res.writeHead(400);
        return res.end();
    }
    let file = path.join(root, urlPath);
    if (!file.startsWith(root)) {
        res.writeHead(403);
        return res.end();
    }
    fs.stat(file, (err, stat) => {
        if (err || !stat.isFile()) file = path.join(root, 'index.html');
        res.writeHead(200, { 'Content-Type': TYPES[path.extname(file)] || 'application/octet-stream' });
        fs.createReadStream(file).pipe(res);
    });
}).listen(port, '0.0.0.0', () => console.log(`Client on port ${port}`));
