import type { InjectionKey, Ref } from 'vue'
import { inject } from 'vue'

export interface EndDrawerContext {
  isOpen: Readonly<Ref<boolean>>
  isDesktop: Readonly<Ref<boolean>>
  isStartDrawerOpen: Readonly<Ref<boolean>>
  toggle: () => void
  open: () => void
  close: () => void
}

export const END_DRAWER_KEY: InjectionKey<EndDrawerContext> = Symbol('endDrawer')

export function useEndDrawer(): EndDrawerContext | undefined {
  return inject(END_DRAWER_KEY, undefined)
}
