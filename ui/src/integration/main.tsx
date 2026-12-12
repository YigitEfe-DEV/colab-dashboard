import React from 'react';
import ReactDOM from 'react-dom/client';
import { IntegrationApp } from './IntegrationApp';
import '../styles/theme.css';
import './integration.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <IntegrationApp />
  </React.StrictMode>
);
