import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

// Placeholder scaffold. The workbench UI is built in tasks 9.x.
const root = document.getElementById('root')
if (root) {
  createRoot(root).render(
    <StrictMode>
      <p>psychtool web2</p>
    </StrictMode>,
  )
}
