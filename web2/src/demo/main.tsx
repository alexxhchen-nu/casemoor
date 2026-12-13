import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { DemoPage } from './DemoPage'
import '../styles/tokens.css'
import '../styles/fonts.css'
import '../styles/shell.css'
import '../styles/components.css'

const root = document.getElementById('root')
if (root) {
  createRoot(root).render(
    <StrictMode>
      <DemoPage />
    </StrictMode>,
  )
}
