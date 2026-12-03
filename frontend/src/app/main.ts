import { createApp } from 'vue'

import { client } from '@/api/generated/client.gen'
import { reportUnauthorized } from '@/api/unauthorized'

import App from './App.vue'
import { router } from './router'
import './theme.css'

reportUnauthorized(client)
createApp(App).use(router).mount('#app')
