/* eslint-disable react-refresh/only-export-components -- context + provider
   and its consumer hook intentionally live together for a compact auth API. */
import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api } from '../api/client'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    try {
      await api.get('/csrf/') // make sure the CSRF cookie exists for later POSTs
      const me = await api.get('/me/')
      setUser(me)
    } catch {
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    // Bootstrap fetch on mount: all setState happens after the awaited
    // network calls, so this is not a synchronous setState cascade.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh()
  }, [refresh])

  const login = async (username, password) => {
    await api.post('/login/', { username, password })
    await refresh()
  }

  const register = async (username, email, password) => {
    await api.post('/register/', { username, email, password })
    await refresh()
  }

  const logout = async () => {
    try {
      await api.post('/logout/', {})
    } finally {
      setUser(null)
    }
  }

  const updateProfile = async (data) => {
    const profile = await api.put('/profile/', data)
    setUser((prev) => ({ ...prev, email: profile.email, profile }))
    return profile
  }

  const uploadResume = async (formData) => {
    const profile = await api.upload('/profile/resume/', formData)
    setUser((prev) => ({ ...prev, profile }))
    return profile
  }

  const saveResumeSource = async (data) => {
    const profile = await api.put('/profile/resume/source/', data)
    setUser((prev) => ({ ...prev, profile }))
    return profile
  }

  const resumeStatus = async () => {
    return api.get('/profile/resume/status/')
  }

  // Fill blank profile details (phone, links, education...) from the stored resume.
  const autofillFromResume = async (overwrite = false) => {
    const result = await api.post('/profile/resume/autofill/', { overwrite })
    setUser((prev) => ({ ...prev, email: result.email || prev.email, profile: result }))
    return result
  }

  const runResumeBot = async () => {
  return api.post('/profile/resume/run-bot/', { trigger: true })
  }

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        login,
        register,
        logout,
        updateProfile,
        uploadResume,
        saveResumeSource,
        resumeStatus,
        runResumeBot,
        autofillFromResume,
        refresh,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth() {
  return useContext(AuthContext)
}
