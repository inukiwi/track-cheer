<template>
  <m3e-button
    v-if="!isSubscribed"
    :disabled="busy || disabled"
    variant="filled"
    @click="handleSubscribe"
  >
    <m3e-icon slot="icon" name="notifications" />
    {{ busy ? 'Subscribing…' : 'Subscribe' }}
  </m3e-button>

  <template v-else>
    <m3e-button :disabled="busy || disabled" variant="tonal">
      <m3e-icon slot="icon" name="notifications_active" />
      {{ subscriptionLabel }}
      <m3e-icon slot="trailing-icon" name="arrow_drop_down" />
      <m3e-menu-trigger :for="menuId" />
    </m3e-button>

    <m3e-menu :id="menuId" position-x="before">
      <m3e-menu-item-checkbox
        :checked="subscribeRaces"
        :disabled="busy || disabled"
        @click="handleToggleScope('races', $event)"
      >
        Races
      </m3e-menu-item-checkbox>
      <m3e-menu-item-checkbox
        :checked="subscribePractice"
        :disabled="busy || disabled"
        @click="handleToggleScope('practice', $event)"
      >
        Practice sessions
      </m3e-menu-item-checkbox>
      <m3e-divider />
      <m3e-menu-item class="menu-item-danger" :disabled="busy || disabled" @click="handleUnsubscribe">
        <m3e-icon slot="icon" name="notifications_off" />
        Unsubscribe
      </m3e-menu-item>
    </m3e-menu>
  </template>
</template>

<script setup lang="ts">
import type { M3eMenuItemCheckboxElement } from '@m3e/web/menu'
import { M3eSnackbar } from '@m3e/web/snackbar'
import { computed, ref, useId } from 'vue'
import { userService } from '@/services/user'
import { usePushPromptStore } from '@/stores/pushPrompt'

export interface SubscriptionControlState {
  is_subscribed: boolean
  subscribe_races: boolean
  subscribe_practice: boolean
}

const props = withDefaults(
  defineProps<{
    username: string
    displayName: string
    isSubscribed: boolean
    subscribeRaces: boolean
    subscribePractice: boolean
    defaultScope?: 'races' | 'practice'
    disabled?: boolean
  }>(),
  {
    defaultScope: 'races',
    disabled: false,
  },
)

const emit = defineEmits<{
  updated: [state: SubscriptionControlState]
}>()

const menuId = `subscription-menu-${useId()}`
const busy = ref(false)
const pushPromptStore = usePushPromptStore()

const subscriptionLabel = computed(() => {
  if (props.subscribeRaces && props.subscribePractice) return 'Subscribed · All'
  if (props.subscribePractice) return 'Subscribed · Practice'
  if (props.subscribeRaces) return 'Subscribed · Races'
  return 'Subscribed'
})

async function handleSubscribe(): Promise<void> {
  if (busy.value || props.disabled) return
  busy.value = true
  const initialPrefs =
    props.defaultScope === 'practice'
      ? { subscribe_races: false, subscribe_practice: true }
      : { subscribe_races: true, subscribe_practice: false }

  try {
    const result = await userService.subscribeToUser(props.username, initialPrefs)
    emit('updated', {
      is_subscribed: true,
      subscribe_races: result.subscribe_races,
      subscribe_practice: result.subscribe_practice,
    })
    M3eSnackbar.open(
      props.defaultScope === 'practice'
        ? `Subscribed to ${props.displayName}'s practice sessions`
        : `Subscribed to ${props.displayName}'s races`,
      { duration: 3500 },
    )
    void pushPromptStore.promptAfterSubscribe(props.displayName, props.defaultScope)
  } catch (err) {
    M3eSnackbar.open(err instanceof Error ? err.message : 'Unable to update subscription', {
      duration: 4000,
    })
  } finally {
    busy.value = false
  }
}

async function handleToggleScope(scope: 'races' | 'practice', event: Event): Promise<void> {
  const target = event.currentTarget as M3eMenuItemCheckboxElement | null
  if (!target || busy.value || props.disabled) {
    event.preventDefault()
    return
  }

  const currentChecked = scope === 'races' ? props.subscribeRaces : props.subscribePractice
  const nextChecked = !currentChecked
  const nextRaces = scope === 'races' ? nextChecked : props.subscribeRaces
  const nextPractice = scope === 'practice' ? nextChecked : props.subscribePractice

  if (!nextRaces && !nextPractice) {
    const unsubscribed = await handleUnsubscribe()
    if (!unsubscribed) {
      target.checked = currentChecked
    }
    return
  }

  busy.value = true
  try {
    const updated = await userService.updateSubscription(props.username, {
      subscribe_races: nextRaces,
      subscribe_practice: nextPractice,
    })
    target.checked = scope === 'races' ? updated.subscribe_races : updated.subscribe_practice
    emit('updated', {
      is_subscribed: true,
      subscribe_races: updated.subscribe_races,
      subscribe_practice: updated.subscribe_practice,
    })
  } catch (err) {
    target.checked = currentChecked
    M3eSnackbar.open(err instanceof Error ? err.message : 'Unable to update subscription', {
      duration: 4000,
    })
  } finally {
    busy.value = false
  }
}

async function handleUnsubscribe(): Promise<boolean> {
  if (busy.value || props.disabled) return false
  busy.value = true
  try {
    await userService.unsubscribeFromUser(props.username)
    emit('updated', {
      is_subscribed: false,
      subscribe_races: false,
      subscribe_practice: false,
    })
    M3eSnackbar.open(`Unsubscribed from ${props.displayName}`, { duration: 3500 })
    return true
  } catch (err) {
    M3eSnackbar.open(err instanceof Error ? err.message : 'Unable to unsubscribe', {
      duration: 4000,
    })
    return false
  } finally {
    busy.value = false
  }
}
</script>

<style scoped>
.menu-item-danger {
  --m3e-menu-item-color: var(--md-sys-color-error);
}
</style>
