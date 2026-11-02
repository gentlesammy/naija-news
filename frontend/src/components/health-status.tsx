type HealthStatusProps = {
  available: boolean;
};

export function HealthStatus({ available }: HealthStatusProps) {
  return (
    <p role="status" className="mt-4 text-lg">
      API status: <strong>{available ? "Healthy" : "Unavailable"}</strong>
    </p>
  );
}
