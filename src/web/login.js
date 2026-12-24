const form = document.querySelector('form')
const error = form.querySelector('[role=alert]')
const submit = form.querySelector('button')
const setup = form.getAttribute('action') === '/register'
if (setup) {
  document.title = t('Create administrator · PyFleet')
  document.querySelector('h1').textContent = t('Create administrator')
  document.getElementById('intro').hidden = document.getElementById('repeat').hidden = false
  form.elements.password.autocomplete = 'new-password'
  form.elements.password.minLength = Number(form.dataset.minimum)
  form.elements.password.placeholder = t('At least {n} characters').replace('{n}',form.dataset.minimum)
  form.elements.confirm.disabled = false
  form.elements.confirm.required = true
  submit.textContent = t('Create account and sign in')
}
form.onsubmit = async event=>{
  event.preventDefault()
  if (setup && form.elements.password.value!==form.elements.confirm.value) {
    error.hidden = false
    error.textContent = t('Passwords do not match.')
    return
  }
  error.hidden = true
  submit.disabled = true
  try {
    const response = await fetch(form.action, {
      method:'POST', headers:{'X-PyFleet':'1','Content-Type':'application/json'},
      body: JSON.stringify(Object.fromEntries(new FormData(form)))
    })
    if (response.ok) return location.replace('/')
    error.textContent = translateMessage((await response.json()).error)
  } catch {
    error.textContent = t('Could not connect to PyFleet.')
  }
  error.hidden = false
  form.elements.password.value = form.elements.confirm.value = ''
  form.elements.password.focus()
  submit.disabled = false
}
