import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
const buildId=Date.now().toString(36);
export default defineConfig({define:{__PASSAI_BUILD_ID__:JSON.stringify(buildId)},plugins:[react(),{
  name:'passai-build-marker',
  /** Stamp the same public buildId into HTML and JavaScript so cached clients can detect a newer server bundle. */
  transformIndexHtml(html){return html.replace('</head>',`<meta name="passai-build" content="${buildId}"></head>`);},
}],server:{proxy:{'/api':'http://127.0.0.1:8000'}}});
