import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useAsync } from "../hooks/useAsync";
import { Pagination } from "../components/Pagination";
import { EmptyBlock, ErrorBlock, LoadingBlock } from "../components/StateBlock";
import { personName, personType } from "../lib/plain";

const LIMIT = 15;

export function Users() {
  const [offset, setOffset] = useState(0);
  const people = useAsync(() => api.listUsers({ limit: LIMIT, offset }), [offset]);

  return (
    <div>
      <header className="page-header">
        <div>
          <h1 className="page-header__title">People</h1>
          <p className="page-header__subtitle">
            Everyone who uses the website. Each person is compared with their own habits.
          </p>
        </div>
      </header>

      {people.loading && <LoadingBlock label="Loading people" />}
      {people.error && <ErrorBlock message={people.error} />}
      {people.data?.items.length === 0 && <EmptyBlock message="No people found." />}
      {people.data && people.data.items.length > 0 && (
        <>
          <div className="scroll-x">
            <table className="table table--cards">
              <thead>
                <tr>
                  <th>Person</th>
                  <th className="num">Strange visits</th>
                  <th className="num">All visits</th>
                  <th><span className="sr-only">Open</span></th>
                  <th>Kind of user</th>
                </tr>
              </thead>
              <tbody>
                {people.data.items.map((u) => (
                  <tr key={u.user_id}>
                    <td><strong>{personName(u.username)}</strong></td>
                    <td className="num" data-label="Strange visits">{u.flagged_session_count}</td>
                    <td className="num" data-label="All visits">{u.total_sessions}</td>
                    <td><Link to={`/users/${u.user_id}`} className="button button--small">Open</Link></td>
                    <td>{personType(u.persona)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pagination total={people.data.total} limit={LIMIT} offset={offset} onOffsetChange={setOffset} />
        </>
      )}
    </div>
  );
}
