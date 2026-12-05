const byId = id => document.getElementById(id)
const dialog = byId('confirm')
let unit, configured, target

async function api(action, body) {
  const options = body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body)
  }
  const response = await fetch('/api/admin/' + action, options)
  const result = await response.json()
  if (!response.ok) {
    if (response.status === 401) showLogin()
    throw new Error(result.error)
  }
  return result
}

function showLogin() {
  if (dialog.open) dialog.close()
  target = null
  byId('families').replaceChildren()
  byId('lock').hidden = true
  byId('login').hidden = false
  byId('credentials').reset()
  byId('parent-field').hidden = configured
  byId('credentials').elements.parent_password.required = !configured
  byId('credentials').elements.password.autocomplete = configured ? 'current-password' : 'new-password'
  byId('login-title').textContent = configured ? 'Admin sign-in' : 'Set up unit admin'
  byId('help').textContent = configured ? 'Use this Pi’s admin password.' : 'Sign in to the family workspace as the parent first, then choose a separate admin password of at least 8 characters.'
  byId('submit').textContent = configured ? 'Unlock portal' : 'Create admin password'
}

function accountRow(account, family) {
  const row = document.createElement('div')
  row.className = 'section-head'
  const title = document.createElement(family ? 'h2' : 'span')
  title.textContent = account.name
  const remove = document.createElement('button')
  remove.textContent = family ? 'Delete parent' : 'Delete child'
  remove.addEventListener('click', () => {
    target = account
    const names = account.children?.map(child => child.name)
    byId('impact').textContent = names?.length
      ? 'Deleting ' + account.name + ' also deletes these children and their records: ' + names.join(', ') + '.'
      : 'Permanently delete ' + account.name + ' and its records on this unit.'
    byId('deletion').reset()
    dialog.querySelector('.error').textContent = ''
    byId('confirm-label').firstChild.textContent = 'Type “' + account.name + '” to confirm'
    dialog.showModal()
  })
  row.append(title, remove)
  return row
}

async function loadAccounts() {
  const result = await api('accounts')
  unit = result.unit
  byId('login').hidden = true
  byId('lock').hidden = false
  const list = byId('families')
  list.replaceChildren()
  if (!result.families.length) list.textContent = 'This unit has no family accounts.'
  for (const family of result.families) {
    const card = document.createElement('article')
    card.className = 'card'
    card.append(accountRow(family, true))
    const children = document.createElement('ul')
    for (const child of family.children) {
      const item = document.createElement('li')
      item.append(accountRow(child, false))
      children.append(item)
    }
    if (family.children.length) card.append(children)
    else card.append(document.createTextNode('No child accounts.'))
    list.append(card)
  }
}

byId('credentials').onsubmit = async event => {
  event.preventDefault()
  const form = event.currentTarget
  byId('submit').disabled = true
  try {
    await api(configured ? 'login' : 'enroll', Object.fromEntries(new FormData(form)))
    configured = true
    form.reset()
    byId('message').textContent = ''
    await loadAccounts()
  } catch (error) { byId('message').textContent = error.message }
  finally { byId('submit').disabled = false }
}
byId('cancel').onclick = () => dialog.close()
byId('deletion').onsubmit = async event => {
  event.preventDefault()
  const form = event.currentTarget
  const submit = form.querySelector('button.primary')
  submit.disabled = true
  try {
    await api('delete', {unit, id:target.id, ref:target.ref, confirm:form.elements.confirm.value,
      children:target.children?.map(child => child.ref).sort()})
    dialog.close()
    byId('message').textContent = target.name + ' was deleted.'
    target = null
    await loadAccounts()
  } catch (error) {
    if (dialog.open) dialog.querySelector('.error').textContent = error.message
    else byId('message').textContent = error.message
  } finally { submit.disabled = false }
}
byId('lock').onclick = async () => {
  try { await api('logout', {}); showLogin(); byId('message').textContent = 'Portal locked.' }
  catch (error) { byId('message').textContent = error.message }
}
async function start() {
  try {
    const status = await api('status')
    configured = status.configured
    byId('unit').textContent = 'Coco unit ' + status.unit.slice(0, 8).toUpperCase()
    showLogin()
    if (configured) await loadAccounts()
  } catch (error) { byId('message').textContent = error.message }
}
window.addEventListener('pageshow', event => { if (event.persisted) start() })
start()
