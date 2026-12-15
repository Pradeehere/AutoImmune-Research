import React from 'react';
import ReactDOM from 'react-dom/client';
import { App } from './App';
import { Operations } from './Operations';
import { ErrorBoundary } from './components/common/ErrorBoundary';
import './styles/globals.css';

ReactDOM.createRoot(document.getElementById('root') as HTMLElement).render(
  <React.StrictMode>
    <ErrorBoundary label="The research console">
      {window.location.pathname === '/operations' ? <Operations /> : <App />}
    </ErrorBoundary>
  </React.StrictMode>
);
