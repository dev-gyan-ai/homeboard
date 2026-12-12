import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { unwrap } from "@/api/errors";

export function useHealth() {
  return useQuery({
    queryKey: ["system", "health"],
    queryFn: async () => unwrap(await api.GET("/api/health")),
    retry: false,
  });
}
