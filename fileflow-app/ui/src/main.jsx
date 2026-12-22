import {MotionConfig} from 'framer-motion';
import React from 'react'
import ReactDOM from 'react-dom/client'
import { HashRouter } from 'react-router-dom'
import App from './App.jsx'
import { QueryClientProvider } from '@tanstack/react-query'
import { queryClient } from './lib/queryClient'
import ErrorBoundary from './components/common/ErrorBoundary.jsx'
import './styles/global.scss'
import './utils/frameTiming.js'
import 'react-toastify/dist/ReactToastify.css'

// A file dropped on the window must never navigate the app away to that file.
// The search screen reads dropped paths through window.__fileflowDrop (see main.py).
['dragover', 'drop'].forEach((type) => window.addEventListener(type, (event) => event.preventDefault()));

ReactDOM.createRoot(document.getElementById('root')).render(
  <QueryClientProvider client={queryClient}><MotionConfig reducedMotion="user" transition={{duration:0.18,ease:[0.22,1,0.36,1]}}><HashRouter>
    <ErrorBoundary variant="app"><App /></ErrorBoundary>
  </HashRouter></MotionConfig></QueryClientProvider>,
)
