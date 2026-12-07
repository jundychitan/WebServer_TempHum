import './app.css';
import { mount } from 'svelte';
import App from './App.svelte';
import { startLive } from './lib/live.svelte.js';

startLive();
mount(App, { target: document.getElementById('app') });
