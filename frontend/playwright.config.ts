import {defineConfig} from '@playwright/test';
export default defineConfig({testDir:'tests',timeout:120000,use:{baseURL:process.env.PASSAI_E2E_BASE_URL||'http://127.0.0.1:8000',channel:'msedge',headless:true,viewport:{width:1440,height:1000},trace:'retain-on-failure'},reporter:[['list'],['html',{open:'never'}]],workers:1});
