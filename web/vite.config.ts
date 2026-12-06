import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// For local development, copy public/config.example.json to public/config.json with your stack outputs.
export default defineConfig({ plugins: [react()] });
