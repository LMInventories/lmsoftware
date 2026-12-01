// Rows added to a fixed section (meters, keys, alarms ...). The mobile app keeps their values in
// reportData[sectionId][eid]; this editor keeps them on the _extra entry. A value on the entry wins,
// matching the PDF.

export function mergeExtraRows(section) {
  return (section?._extra ?? []).map(entry => {
    const row = { ...entry }
    for (const [key, value] of Object.entries(section[entry._eid] ?? {})) {
      if (value && !row[key]) row[key] = value
    }
    return row
  })
}

// Writes the entry, and the phone's copy when there is one, so a cleared or edited value doesn't
// reappear from the other.
export function setExtraRowField(section, eid, field, value) {
  const entry = section?._extra?.find(r => r._eid === eid)
  if (!entry) return
  entry[field] = value
  if (field !== 'name' && section[eid]) section[eid][field] = value
}
