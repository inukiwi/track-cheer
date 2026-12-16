import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import HomeView from '@/views/HomeView.vue'
import LoginView from '@/views/LoginView.vue'
import RegisterView from '@/views/RegisterView.vue'

export type LayoutName = 'main' | 'empty'

declare module 'vue-router' {
  interface RouteMeta {
    layout?: LayoutName
    requiresAuth?: boolean
    requiresAdmin?: boolean
    guestOnly?: boolean
    fullWidth?: boolean
    hasEndDrawer?: boolean
  }
}

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/',
      name: 'home',
      component: HomeView,
      meta: { layout: 'main', requiresAuth: true },
    },
    {
      path: '/subscriptions',
      name: 'subscriptions',
      component: () => import('@/views/SubscriptionsView.vue'),
      meta: { layout: 'main', requiresAuth: true },
    },
    {
      path: '/admin',
      name: 'admin',
      component: () => import('@/views/AdminView.vue'),
      meta: { layout: 'main', requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/user/:username',
      name: 'user-profile',
      component: () => import('@/views/UserProfileView.vue'),
      meta: { layout: 'main', requiresAuth: false },
    },
    {
      path: '/user/:username/race/:slug',
      name: 'race',
      component: () => import('@/views/RaceView.vue'),
      meta: {
        layout: 'main',
        requiresAuth: false,
        fullWidth: true,
        hasEndDrawer: true,
      },
    },
    {
      path: '/race/:uid',
      name: 'race-by-uid',
      component: () => import('@/views/RaceView.vue'),
      meta: {
        layout: 'main',
        requiresAuth: false,
        fullWidth: true,
        hasEndDrawer: true,
      },
    },
    {
      path: '/login',
      name: 'login',
      component: LoginView,
      meta: { layout: 'empty', guestOnly: true },
    },
    {
      path: '/register',
      name: 'register',
      component: RegisterView,
      meta: { layout: 'empty', guestOnly: true },
    },
    {
      path: '/verify-email',
      name: 'verify-email',
      component: () => import('@/views/VerifyEmailView.vue'),
      meta: { layout: 'empty' },
    },
    {
      path: '/forgot-password',
      name: 'forgot-password',
      component: () => import('@/views/ForgotPasswordView.vue'),
      meta: { layout: 'empty', guestOnly: true },
    },
    {
      path: '/reset-password',
      name: 'reset-password',
      component: () => import('@/views/ResetPasswordView.vue'),
      meta: { layout: 'empty' },
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/',
    },
  ],
})

router.beforeEach(async (to) => {
  const authStore = useAuthStore()
  if (!authStore.initialized) {
    await authStore.initialize()
  }

  if (to.meta.requiresAuth && !authStore.isAuthenticated) {
    return {
      name: 'login',
      query: to.fullPath !== '/' ? { redirect: to.fullPath } : undefined,
    }
  }

  if (to.meta.requiresAdmin && !authStore.isAdmin) {
    return { name: 'home' }
  }

  if (to.meta.guestOnly && authStore.isAuthenticated) {
    return { name: 'home' }
  }
})

export default router
