import { ref } from 'vue'

// Open/closed state for a page's collapsible panels, remembered per browser.
//   const panels = usePanelToggles('reports-settings', ['branding'])  // open by default
//   panels.isOpen('colour'), panels.toggle('colour'), panels.headerAttrs('colour')
export function usePanelToggles(storageKey, defaultOpen = []) {
  const key = `panels:${storageKey}`
  let initial = defaultOpen
  try {
    const saved = JSON.parse(localStorage.getItem(key))
    if (Array.isArray(saved)) initial = saved
  } catch { /* fall back to defaults */ }
  const open = ref(new Set(initial))

  function toggle(id) {
    const next = new Set(open.value)
    next.has(id) ? next.delete(id) : next.add(id)
    open.value = next
    localStorage.setItem(key, JSON.stringify([...next]))
  }
  const isOpen = id => open.value.has(id)

  // Spread onto a panel header: clickable and keyboard-operable.
  function headerAttrs(id) {
    return {
      role: 'button',
      tabindex: 0,
      'aria-expanded': isOpen(id),
      onClick: () => toggle(id),
      onKeydown: e => {
        if (e.target !== e.currentTarget) return
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(id) }
      },
    }
  }

  return { isOpen, toggle, headerAttrs }
}
