window.__ModuleLoader__ = {
  load({ factory }) {
    const plugin = factory((name) => {
      if (name === 'react') return window.React
      throw new Error('Unsupported client dependency: ' + name)
    })
    plugin.apply({
      effect: (install) => install(),
      slots: {
        inject: (slot, register) => register(),
        register(slot, Component) {
          if (slot.name !== 'main') return
          const root = window.ReactDOM.createRoot(document.getElementById('root'))
          root.render(window.React.createElement(Component))
          return () => root.unmount()
        },
      },
    })
  },
}
