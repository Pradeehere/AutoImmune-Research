import React from 'react';
import ReactDOM from 'react-dom/client';
import { App, preloadPage } from './App';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import { SiteBackdrop, DepthEffects } from './lib/depth';
import '@fontsource-variable/inter';
import '@fontsource-variable/source-serif-4/wght.css';
import '@fontsource-variable/source-serif-4/wght-italic.css';
import '@fontsource-variable/jetbrains-mono';
import './styles/globals.css';

const render = () => ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <ErrorBoundary label="AutoImmune">
      <SiteBackdrop />
      <DepthEffects />
      <App />
    </ErrorBoundary>
  </React.StrictMode>
);
// The first page is drawn with its code already here. A page that cannot be loaded is reported by the app itself.
void preloadPage(window.location.pathname).then(render, render);
