import { Navigate, useParams } from "react-router-dom";

/** Redirects an old URL with an :id to its new place, for example /crm/clients/:id -> /sales/customers/:id. */
export default function ParamRedirect({ to }) {
  const { id } = useParams();
  return <Navigate to={to.replace(":id", id)} replace />;
}
