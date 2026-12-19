<template>
  <div class="main-layout">
    <m3e-app-bar class="app-bar">
      <m3e-icon-button
        v-if="isAuthenticated"
        slot="leading"
        aria-label="Toggle navigation drawer"
        toggle
        :selected="startDrawerOpen"
      >
        <m3e-icon name="menu" />
        <m3e-icon slot="selected" name="menu_open" />
        <m3e-drawer-toggle for="nav-drawer" />
      </m3e-icon-button>

      <router-link v-if="isAuthenticated" slot="title" class="brand-link" to="/">
        <BrandMark :size="24" />
        <span>Track &amp; Cheer</span>
      </router-link>
      <span v-else slot="title" class="brand-title">
        <BrandMark :size="24" />
        <span>Track &amp; Cheer</span>
      </span>

      <div slot="trailing" class="app-bar-actions">
        <template v-if="isAuthenticated">
          <template v-if="authStore.displayName">
            <m3e-button
              id="account-profile-button"
              class="account-button"
              variant="text"
              aria-label="Edit profile"
              @click="openProfileDialog"
            >
              <m3e-icon slot="icon" name="account_circle" />
              <span class="account-name">{{ authStore.displayName }}</span>
            </m3e-button>
            <m3e-tooltip for="account-profile-button" position="below">Edit profile</m3e-tooltip>

            <m3e-icon-button
              class="account-icon-button"
              aria-label="Edit profile"
              @click="openProfileDialog"
            >
              <m3e-icon name="account_circle" />
            </m3e-icon-button>
          </template>
          <m3e-button variant="text" @click="handleLogout">
            <m3e-icon slot="icon" name="logout" />
            Sign out
          </m3e-button>
        </template>

        <m3e-button v-else variant="text" @click="handleSignIn">
          <m3e-icon slot="icon" name="login" />
          Sign in
        </m3e-button>
      </div>
    </m3e-app-bar>

    <m3e-drawer-container
      ref="drawerContainerRef"
      class="drawer-container"
      start-mode="auto"
      end-mode="auto"
      @change="handleDrawerChange"
    >
      <nav v-if="isAuthenticated" id="nav-drawer" slot="start" aria-label="Primary navigation">
        <m3e-nav-menu>
          <m3e-nav-menu-item
            v-for="item in navItems"
            :key="item.key"
            :selected="isNavItemSelected(item)"
          >
            <m3e-icon slot="icon" :name="item.icon" aria-hidden="true" />
            <router-link slot="label" :to="item.to" @click="closeDrawerIfOverlay">
              {{ item.label }}
            </router-link>
          </m3e-nav-menu-item>
        </m3e-nav-menu>
      </nav>

      <aside
        v-if="hasEndDrawer"
        id="end-drawer"
        slot="end"
        class="end-drawer"
        aria-label="Details panel"
      />

      <div class="content-shell">
        <div class="content-frame">
          <m3e-content-pane
            class="content-pane"
            :class="{ 'content-pane--full': isFullWidth }"
          >
            <main
              class="page-content"
              :class="{ 'page-content--full': isFullWidth, 'page-content--with-sheet': hasMobileSheet }"
            >
              <slot />
            </main>
          </m3e-content-pane>
          <div
            id="page-fab"
            class="page-fab-slot"
            :class="{ 'page-fab-slot--above-sheet': hasMobileSheet }"
          />
          <div v-if="isAuthenticated" class="push-banner-slot">
            <WebPushPromptBanner />
          </div>
        </div>

        <template v-if="hasEndDrawer && isDesktop">
          <m3e-icon-button
            id="end-drawer-pull-tab"
            class="end-drawer-pull-tab"
            variant="tonal"
            width="narrow"
            toggle
            :selected="endDrawerOpen"
            :aria-label="endDrawerOpen ? 'Hide race details' : 'Show race details'"
          >
            <m3e-icon name="chevron_left" />
            <m3e-icon slot="selected" name="chevron_right" />
            <m3e-drawer-toggle for="end-drawer" />
          </m3e-icon-button>
          <m3e-tooltip for="end-drawer-pull-tab" position="before">
            {{ endDrawerOpen ? 'Hide race details' : 'Show race details' }}
          </m3e-tooltip>
        </template>
      </div>
    </m3e-drawer-container>

    <div id="mobile-bottom-sheet" />

    <ProfileDialog v-if="isAuthenticated" ref="profileDialogRef" />
  </div>
</template>

<script setup lang="ts">
import type { M3eDrawerContainerElement } from '@m3e/web/drawer-container'
import { computed, nextTick, onBeforeUnmount, onMounted, provide, readonly, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BrandMark from '@/components/BrandMark.vue'
import ProfileDialog from '@/components/ProfileDialog.vue'
import WebPushPromptBanner from '@/components/WebPushPromptBanner.vue'
import { END_DRAWER_KEY } from '@/composables/useEndDrawer'
import { useAuthStore } from '@/stores/auth'
import { usePushPromptStore } from '@/stores/pushPrompt'
import { formatUsernameForUrl } from '@/utils/user'

interface NavItem {
  key: string
  name: string
  label: string
  icon: string
  to: string
}

const authStore = useAuthStore()
const pushPromptStore = usePushPromptStore()
const route = useRoute()
const router = useRouter()

const navItems = computed<NavItem[]>(() => {
  const items: NavItem[] = [
    { key: 'home', name: 'home', label: 'Home', icon: 'home', to: '/' },
    {
      key: 'subscriptions',
      name: 'subscriptions',
      label: 'Subscriptions',
      icon: 'notifications',
      to: '/subscriptions',
    },
  ]
  if (authStore.user?.username) {
    items.push({
      key: 'my-profile',
      name: 'user-profile',
      label: 'My Profile',
      icon: 'person',
      to: `/user/${formatUsernameForUrl(authStore.user.username)}`,
    })
  }
  if (authStore.isAdmin) {
    items.push({
      key: 'admin',
      name: 'admin',
      label: 'Admin',
      icon: 'admin_panel_settings',
      to: '/admin',
    })
  }
  return items
})

function isNavItemSelected(item: NavItem): boolean {
  if (item.key === 'my-profile') {
    const paramUsername = typeof route.params.username === 'string' ? route.params.username : ''
    const ownUsername = authStore.user?.username ?? ''
    return (
      route.name === 'user-profile' &&
      Boolean(ownUsername) &&
      paramUsername.trim().toLowerCase() === ownUsername.trim().toLowerCase()
    )
  }
  return route.name === item.name
}

const drawerContainerRef = ref<M3eDrawerContainerElement | null>(null)
const profileDialogRef = ref<InstanceType<typeof ProfileDialog> | null>(null)
const startDrawerOpen = ref(false)
const endDrawerOpen = ref(false)

const isAuthenticated = computed(() => authStore.isAuthenticated)
const isFullWidth = computed(() => Boolean(route.meta.fullWidth))
const hasEndDrawer = computed(() => Boolean(route.meta.hasEndDrawer))

const desktopMediaQuery = window.matchMedia('(min-width: 960px)')
const isDesktop = ref(desktopMediaQuery.matches)
const hasMobileSheet = computed(() => hasEndDrawer.value && !isDesktop.value)

function handleDesktopMediaChange(event: MediaQueryListEvent): void {
  isDesktop.value = event.matches
}

onMounted(() => {
  desktopMediaQuery.addEventListener('change', handleDesktopMediaChange)
})

onBeforeUnmount(() => {
  desktopMediaQuery.removeEventListener('change', handleDesktopMediaChange)
})

async function syncDrawersForRoute(): Promise<void> {
  await nextTick()
  const container = drawerContainerRef.value
  if (!container) return

  const desktop = isDesktop.value
  const nextStart = isAuthenticated.value && !isFullWidth.value && desktop
  const nextEnd = hasEndDrawer.value && desktop

  container.start = nextStart
  container.end = nextEnd
  startDrawerOpen.value = nextStart
  endDrawerOpen.value = nextEnd
}

watch(
  [() => route.meta.hasEndDrawer, () => route.meta.fullWidth, isAuthenticated, isDesktop],
  () => {
    void syncDrawersForRoute()
  },
  { immediate: true },
)

watch(
  () => authStore.user?.uid,
  (uid) => {
    if (uid) {
      void pushPromptStore.refresh()
    } else {
      pushPromptStore.reset()
    }
  },
  { immediate: true },
)

function handleDrawerChange(): void {
  const container = drawerContainerRef.value
  if (!container) return
  startDrawerOpen.value = Boolean(container.start)
  endDrawerOpen.value = Boolean(container.end)
}

function toggleEndDrawer(): void {
  const container = drawerContainerRef.value
  if (!container) return
  container.end = !container.end
  endDrawerOpen.value = Boolean(container.end)
  container.dispatchEvent(new Event('change', { bubbles: true }))
}

function openEndDrawer(): void {
  const container = drawerContainerRef.value
  if (!container || container.end) return
  container.end = true
  endDrawerOpen.value = true
  container.dispatchEvent(new Event('change', { bubbles: true }))
}

function closeEndDrawer(): void {
  const container = drawerContainerRef.value
  if (!container?.end) return
  container.end = false
  endDrawerOpen.value = false
  container.dispatchEvent(new Event('change', { bubbles: true }))
}

provide(END_DRAWER_KEY, {
  isOpen: readonly(endDrawerOpen),
  isDesktop: readonly(isDesktop),
  isStartDrawerOpen: readonly(startDrawerOpen),
  toggle: toggleEndDrawer,
  open: openEndDrawer,
  close: closeEndDrawer,
})

function openProfileDialog(): void {
  void profileDialogRef.value?.open()
}

async function handleLogout(): Promise<void> {
  await authStore.logout()
  await router.push('/login')
}

async function handleSignIn(): Promise<void> {
  await router.push({
    name: 'login',
    query: route.fullPath && route.fullPath !== '/' ? { redirect: route.fullPath } : undefined,
  })
}

function closeDrawerIfOverlay(): void {
  const container = drawerContainerRef.value
  if (container?.start && window.matchMedia('(max-width: 959.98px)').matches) {
    container.start = false
    startDrawerOpen.value = false
    container.dispatchEvent(new Event('change', { bubbles: true }))
  }
}
</script>

<style scoped>
.main-layout {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  background-color: var(--md-sys-color-surface-container-low);
}

.app-bar {
  --m3e-app-bar-container-color: var(--md-sys-color-surface-container-low);
  --m3e-app-bar-container-color-on-scroll: var(--md-sys-color-surface-container-low);
}

.brand-link,
.brand-title {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  width: fit-content;
}

.brand-link {
  color: inherit;
  text-decoration: none;
}

.drawer-container {
  min-height: 0;
  --m3e-drawer-container-color: var(--md-sys-color-surface-container-low);
  --m3e-drawer-container-width: 17.5rem;
}

.content-shell {
  position: relative;
  overflow: clip;
  height: 100%;
  padding: 0 1rem 1rem;
  transition: padding-inline var(--md-sys-motion-duration-medium4)
    var(--md-sys-motion-easing-standard);
}

.end-drawer-pull-tab {
  position: absolute;
  right: 0;
  top: 50%;
  transform: translateY(-50%);
  z-index: 6;
  filter: drop-shadow(-2px 0 6px rgb(0 0 0 / 0.28));
  --m3e-icon-button-container-height: 4.5rem;
  --m3e-icon-button-narrow-leading-space: 0.5rem;
  --m3e-icon-button-narrow-trailing-space: 0.5rem;
  --m3e-icon-button-start-start-shape: var(--md-sys-shape-corner-medium);
  --m3e-icon-button-end-start-shape: var(--md-sys-shape-corner-medium);
  --m3e-icon-button-start-end-shape: 0;
  --m3e-icon-button-end-end-shape: 0;
  --m3e-tonal-icon-button-selected-container-color: var(--md-sys-color-secondary-container);
  --m3e-tonal-icon-button-selected-icon-color: var(--md-sys-color-on-secondary-container);
  --m3e-tonal-icon-button-hover-selected-icon-color: var(--md-sys-color-on-secondary-container);
  --m3e-tonal-icon-button-hover-selected-state-layer-color: var(--md-sys-color-on-secondary-container);
  --m3e-tonal-icon-button-focus-selected-icon-color: var(--md-sys-color-on-secondary-container);
  --m3e-tonal-icon-button-focus-selected-state-layer-color: var(--md-sys-color-on-secondary-container);
  --m3e-tonal-icon-button-pressed-selected-icon-color: var(--md-sys-color-on-secondary-container);
  --m3e-tonal-icon-button-pressed-selected-state-layer-color: var(--md-sys-color-on-secondary-container);
}

.content-frame {
  position: relative;
  height: 100%;
}

.page-fab-slot {
  position: absolute;
  right: 1.5rem;
  bottom: 1.5rem;
  z-index: 5;
  pointer-events: none;
}

.page-fab-slot > * {
  pointer-events: auto;
}

.push-banner-slot {
  position: absolute;
  top: 0.75rem;
  left: 50%;
  transform: translateX(-50%);
  z-index: 7;
  width: min(38rem, calc(100% - 1.5rem));
  pointer-events: none;
}

.push-banner-slot > * {
  pointer-events: auto;
}

@media (min-width: 960px) {
  .drawer-container[start] .content-shell {
    padding-inline-start: 0;
  }

  .drawer-container[end] .content-shell {
    padding-inline-end: 0;
  }
}

.content-pane {
  height: 100%;
  --m3e-content-pane-container-color: var(--md-sys-color-surface-container-lowest);
}

.content-pane--full {
  --m3e-content-pane-container-padding: 1rem;
}

.end-drawer {
  width: 23rem;
  max-width: 100%;
  height: auto;
  min-height: 100%;
  padding: 0 1rem 1rem 0.75rem;
}

@media (max-width: 959.98px) {
  .end-drawer {
    width: min(23rem, 90vw);
    padding: 1rem;
  }
}

.app-bar-actions {
  display: flex;
  align-items: center;
  gap: 0.75rem;
}

.account-name {
  display: block;
  max-width: 12rem;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.account-icon-button {
  display: none;
}

.page-content {
  width: 100%;
  max-width: 44rem;
  margin-inline: auto;
  padding-block: 0.25rem 1.25rem;
}

.page-content--full {
  max-width: none;
  padding: 0;
  height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.page-content--full.page-content--with-sheet {
  padding-bottom: 5.5rem;
}

@media (max-width: 767.98px) {
  .page-content--full {
    height: auto;
    min-height: 100%;
  }
}

@media (max-width: 599.98px) {
  .content-shell {
    padding: 0;
  }

  .page-fab-slot {
    right: 1rem;
    bottom: 1rem;
  }

  .content-pane {
    --m3e-content-pane-container-shape: var(--md-sys-shape-corner-extra-large)
      var(--md-sys-shape-corner-extra-large) 0 0;
    --m3e-content-pane-container-padding: 1rem;
  }

  .page-content--full.page-content--with-sheet {
    padding-bottom: 6.5rem;
  }
}

.page-fab-slot.page-fab-slot--above-sheet {
  bottom: 8rem;
}

@media (prefers-reduced-motion: reduce) {
  .content-shell {
    transition: none;
  }
}

@media (max-width: 480px) {
  .account-button {
    display: none;
  }

  .account-icon-button {
    display: inline-flex;
  }
}
</style>
