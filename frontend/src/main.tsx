import React from 'react';
import ReactDOM from 'react-dom/client';
import { App, preloadPage } from './App';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import './styles/globals.css';

const render = () => ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <ErrorBoundary label="AutoImmune">
      <App />
    </ErrorBoundary>
  </React.StrictMode>
);
// The first page is drawn with its code already here. A page that cannot be loaded is reported by the app itself.
void preloadPage(window.location.pathname).then(render, render);
