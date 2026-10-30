import '@xyflow/react/dist/style.css'
import './app/index.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './app/App'
import { initColorScheme } from './shared/lib/color-scheme'
import { locale } from './shared/lib/locale'

// Before the first render, so the page never flashes the other mode.
initColorScheme()
document.documentElement.lang = locale

const root = document.getElementById('root')
if (!root) throw new Error('#root element missing from index.html')

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
