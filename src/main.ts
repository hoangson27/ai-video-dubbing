import { createApp } from 'vue'

async function start() {
  const splash = document.getElementById('startup-screen')
  try {
    const { default: App } = await import('./App.vue')
    const statusLabel = splash?.querySelector('.startup-status')
    createApp(App, {
      devPathsLocked: import.meta.env.DEV && '__TAURI_INTERNALS__' in window,
      onStartupStatus(status: 'checking' | 'complete') {
        if (status === 'checking') {
          if (statusLabel) statusLabel.textContent = 'Đang kiểm tra hệ thống…'
        } else {
          document.getElementById('app')?.removeAttribute('inert')
          splash?.remove()
        }
      },
    }).mount('#app')
  } catch (error) {
    console.error('Could not load AI Video Dubbing', error)
    splash?.setAttribute('data-failed', '')
    splash?.querySelector('.startup-status')?.setAttribute('hidden', '')
    splash?.querySelector('.startup-error')?.removeAttribute('hidden')
  }
}

void start()
