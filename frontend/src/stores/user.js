import { defineStore } from 'pinia'
import { authApi } from '../api'

/** 当前登录的用户。整个应用共用这一份 */
export const useUserStore = defineStore('user', {
  state: () => ({
    user: null,
    // 是否已经向后端问过“我是谁”
    loaded: false,
    pending: null,
  }),

  getters: {
    loggedIn: (state) => !!state.user,
    mustChangePassword: (state) => !!state.user?.must_change_password,
  },

  actions: {
    /** 问后端当前是谁。页面里多个地方同时调用时，只会发一次请求 */
    async fetch() {
      if (this.loaded) return this.user
      if (!this.pending) {
        this.pending = authApi
          .me()
          .then((res) => {
            this.user = res.data
          })
          .catch(() => {
            this.user = null
          })
          .finally(() => {
            this.loaded = true
            this.pending = null
          })
      }
      await this.pending
      return this.user
    },

    async login(form) {
      const res = await authApi.login(form)
      this.user = res.data
      this.loaded = true
    },

    async logout() {
      try {
        await authApi.logout()
      } finally {
        this.reset()
      }
    },

    async changePassword(form) {
      await authApi.changePassword(form)
      if (this.user) this.user.must_change_password = false
    },

    reset() {
      this.user = null
      this.loaded = false
    },
  },
})
