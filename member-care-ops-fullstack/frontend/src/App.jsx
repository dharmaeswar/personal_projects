import { useEffect, useState } from 'react'
import {
  createTask,
  listAppointments,
  listMembers,
  listTasks,
  memberRisk,
  overdue,
  throughput,
  transitionTask,
} from './api.js'

const TASK_TYPES = [
  'annual-wellness-visit',
  'medication-review',
  'care-plan-review',
  'referral-follow-up',
  'post-discharge-check',
]

function RiskPanel({ risk }) {
  if (!risk) return null
  return (
    <section aria-label="Member risk summary">
      <h2>Member risk</h2>
      <p>{risk.total_members} members, average risk score {risk.overall_average_risk_score ?? '—'}</p>
      <table>
        <thead>
          <tr><th>Band</th><th>Members</th><th>Average score</th></tr>
        </thead>
        <tbody>
          {Object.entries(risk.bands).map(([band, data]) => (
            <tr key={band}>
              <td>{band}</td>
              <td>{data.count}</td>
              <td>{data.average_risk_score ?? '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

function TaskBoard({ member, onChanged }) {
  const [tasks, setTasks] = useState([])
  const [appointments, setAppointments] = useState([])
  const [error, setError] = useState('')
  const [form, setForm] = useState({ task_type: TASK_TYPES[0], due_date: '' })

  useEffect(() => {
    let cancelled = false
    Promise.all([listTasks(member.id), listAppointments(member.id)])
      .then(([taskList, apptList]) => {
        if (!cancelled) {
          setTasks(taskList)
          setAppointments(apptList)
        }
      })
      .catch((err) => !cancelled && setError(err.message))
    return () => { cancelled = true }
  }, [member.id])

  async function addTask(event) {
    event.preventDefault()
    setError('')
    try {
      const created = await createTask(member.id, form)
      setTasks((prev) => [...prev, created])
      onChanged()
    } catch (err) {
      setError(err.message)
    }
  }

  async function move(task, action) {
    setError('')
    try {
      const updated = await transitionTask(task.id, action)
      setTasks((prev) => prev.map((t) => (t.id === task.id ? updated : t)))
      onChanged()
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <section aria-label={`Care work for ${member.name}`}>
      <h2>{member.name} — {member.plan}, risk {member.risk_score}</h2>
      {error && <p role="alert">{error}</p>}
      <h3>Care tasks</h3>
      {tasks.length === 0 ? (
        <p>No care tasks yet.</p>
      ) : (
        <ul>
          {tasks.map((task) => (
            <li key={task.id}>
              {task.task_type} — due {task.due_date} — {task.status}
              {task.status === 'open' && (
                <button onClick={() => move(task, 'start')}>Start</button>
              )}
              {task.status === 'in_progress' && (
                <button onClick={() => move(task, 'complete')}>Complete</button>
              )}
              {(task.status === 'open' || task.status === 'in_progress') && (
                <button onClick={() => move(task, 'cancel')}>Cancel</button>
              )}
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={addTask}>
        <label>
          Task type
          <select
            value={form.task_type}
            onChange={(e) => setForm({ ...form, task_type: e.target.value })}
          >
            {TASK_TYPES.map((type) => (
              <option key={type} value={type}>{type}</option>
            ))}
          </select>
        </label>
        <label>
          Due date
          <input
            type="date"
            value={form.due_date}
            onChange={(e) => setForm({ ...form, due_date: e.target.value })}
            required
          />
        </label>
        <button type="submit">Add task</button>
      </form>
      <h3>Appointments</h3>
      {appointments.length === 0 ? (
        <p>No appointments scheduled.</p>
      ) : (
        <ul>
          {appointments.map((appt) => (
            <li key={appt.id}>
              {appt.appointment_type} — {appt.scheduled_at} — {appt.status}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export default function App() {
  const [members, setMembers] = useState([])
  const [selected, setSelected] = useState(null)
  const [risk, setRisk] = useState(null)
  const [stats, setStats] = useState(null)
  const [error, setError] = useState('')

  async function refresh() {
    try {
      const [memberList, riskData, throughputData, overdueData] = await Promise.all([
        listMembers(),
        memberRisk(),
        throughput(7),
        overdue(),
      ])
      setMembers(memberList)
      setRisk(riskData)
      setStats({ throughput: throughputData, overdue: overdueData })
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }

  useEffect(() => { refresh() }, [])

  return (
    <main>
      <h1>Member Care Ops</h1>
      <p>Care coordination for a health plan: members, care tasks, appointments, and analytics.</p>
      {error && <p role="alert">{error}</p>}
      <RiskPanel risk={risk} />
      {stats && (
        <section aria-label="Throughput and overdue work">
          <h2>Operations</h2>
          <p>{stats.throughput.total_completed} tasks completed in the last {stats.throughput.days} days (avg {stats.throughput.daily_average}/day).</p>
          <p>{stats.overdue.count} overdue tasks as of {stats.overdue.as_of}.</p>
        </section>
      )}
      <section aria-label="Members">
        <h2>Members</h2>
        {members.length === 0 ? (
          <p>No members yet.</p>
        ) : (
          <ul>
            {members.map((member) => (
              <li key={member.id}>
                <button onClick={() => setSelected(member)}>
                  {member.name} — {member.plan} — risk {member.risk_score}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {selected && <TaskBoard member={selected} onChanged={refresh} />}
    </main>
  )
}
