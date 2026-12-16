import './m3e'
import './styles/base.css'

import { createPinia } from 'pinia'
import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { registerServiceWorker } from './utils/webPush'

const app = createApp(App)

app.use(createPinia())
app.use(router)

app.mount('#app')

void registerServiceWorker()
