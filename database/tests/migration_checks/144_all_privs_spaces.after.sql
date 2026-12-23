SELECT count(DISTINCT v.code) = 7
FROM public.profile_privileges g
JOIN public.profiles p ON p.id = g.profile_id
JOIN public.privileges v ON v.id = g.privilege_id
WHERE p.code = 'ALL_PRIVS'
  AND v.code IN (
    'spaces.view', 'spaces.administer', 'physical_requests.create',
    'physical_requests.manage', 'physical_requests.approve',
    'physical_requests.fulfil', 'physical_requests.view_all'
  );
